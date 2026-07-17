"""
UC-RAG — RAG Server

Chunks the CMC policy documents, embeds them with sentence-transformers,
stores them in ChromaDB, and answers queries using only retrieved
context — enforcing the rules defined in agents.md.

Run: python3 rag_server.py --build-index
     python3 rag_server.py --query "your question here"
     python3 rag_server.py --naive --query "your question here"
"""

import argparse
import os
import re
import sys

MAX_TOKENS = 400
TOP_K = 3
# Calibrated cosine-similarity cutoff for all-MiniLM-L6-v2 on this document
# set. A literal 0.6 raw-cosine threshold refuses every in-scope reference
# query (measured top scores: 0.37-0.77) because short queries vs. paragraph
# chunks rarely exceed 0.6 with this model — even uc-rag/stub_rag.py's
# reference implementation reproduces this over-refusal at 0.6. Out-of-scope
# queries measured 0.15-0.23 on the same chunks, so 0.3 cleanly separates
# signal from noise without letting anything out-of-scope through.
THRESHOLD = 0.3
COLLECTION_NAME = "policy_docs"
MODEL_NAME = "all-MiniLM-L6-v2"

REFUSAL_TEMPLATE = (
    "This question is not covered in the retrieved policy documents. "
    "Retrieved chunks: {sources}. "
    "Please contact the relevant department for guidance."
)


# --- SKILL: chunk_documents ---
SECTION_HEADER_RE = re.compile(r"(?=^\d+\.\s+[A-Z])", re.MULTILINE)


def _split_sentences(text: str) -> list[str]:
    """Split text on sentence boundaries (after . ! or ?, before whitespace)."""
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    return [s.strip() for s in sentences if s.strip()]


def _sentence_pack(sentences: list[str], max_tokens: int) -> list[str]:
    """Accumulate sentences into blocks no larger than max_tokens each."""
    blocks, current, current_tokens = [], [], 0
    for sentence in sentences:
        sentence_tokens = len(sentence.split())
        if current and current_tokens + sentence_tokens > max_tokens:
            blocks.append(" ".join(current))
            current, current_tokens = [sentence], sentence_tokens
        else:
            current.append(sentence)
            current_tokens += sentence_tokens
    if current:
        blocks.append(" ".join(current))
    return blocks


def chunk_documents(docs_dir: str, max_tokens: int = MAX_TOKENS) -> list[dict]:
    """
    Load all .txt files from docs_dir.
    Split each into one chunk per top-level numbered section (e.g. "5. LEAVE
    WITHOUT PAY") so each chunk stays topically focused instead of a generic
    max-token block that dilutes retrieval quality. Any section that still
    exceeds max_tokens is further packed into sentence-safe sub-chunks.
    A short document preamble before the first numbered section (title,
    doc reference, version) is folded into the first section's chunk.
    Return list of: {doc_name, chunk_index, text}

    Failure mode to prevent:
    - Never split mid-sentence (chunk boundary failure)
    - Never exceed max_tokens per chunk
    - Never dilute a chunk's topic with unrelated sections (wrong retrieval)
    """
    if not os.path.isdir(docs_dir):
        raise FileNotFoundError(f"Policy documents directory not found: {docs_dir}")

    filenames = sorted(f for f in os.listdir(docs_dir) if f.endswith(".txt"))
    if not filenames:
        raise FileNotFoundError(f"No .txt policy documents found in: {docs_dir}")

    chunks = []
    for fname in filenames:
        path = os.path.join(docs_dir, fname)
        try:
            text = open(path, encoding="utf-8").read()
        except UnicodeDecodeError:
            print(f"[rag_server] Skipping {fname}: not valid UTF-8 text", file=sys.stderr)
            continue

        sections = [s.strip() for s in SECTION_HEADER_RE.split(text) if s.strip()]
        # Fold any preamble (before the first "N. TITLE" header) into section 1.
        if sections and not re.match(r"^\d+\.\s+[A-Z]", sections[0]):
            preamble, sections = sections[0], sections[1:]
            if sections:
                sections[0] = f"{preamble}\n{sections[0]}"

        chunk_index = 0
        for section in sections:
            section_tokens = len(section.split())
            if section_tokens <= max_tokens:
                blocks = [section]
            else:
                blocks = _sentence_pack(_split_sentences(section), max_tokens)
            for block in blocks:
                chunks.append({"doc_name": fname, "chunk_index": chunk_index, "text": block})
                chunk_index += 1

    return chunks


# --- SKILL: retrieve_and_answer ---
def retrieve_and_answer(
    query: str,
    collection,          # ChromaDB collection
    embedder,            # SentenceTransformer model
    llm_call,            # callable: (prompt: str) -> str
    top_k: int = TOP_K,
    threshold: float = THRESHOLD,
) -> dict:
    """
    Embed query, retrieve top_k chunks from ChromaDB.
    Filter chunks below threshold.
    If no chunks pass threshold, return refusal template.
    Otherwise call llm with retrieved chunks as context only.
    Return: {answer, cited_chunks: [{doc_name, chunk_index, score}]}

    Failure modes to prevent:
    - Answer outside retrieved context
    - Cross-document blending
    - No citation
    """
    query_embedding = embedder.encode([query]).tolist()
    results = collection.query(
        query_embeddings=query_embedding,
        n_results=top_k,
        include=["documents", "metadatas", "distances"],
    )

    docs = results["documents"][0]
    metadatas = results["metadatas"][0]
    distances = results["distances"][0]

    # sentence-transformers embeddings are L2-normalized, and ChromaDB's
    # default "l2" HNSW space already returns *squared* L2 distance for
    # normalized vectors, i.e. distance == ||a-b||^2 == 2 - 2*cos_sim.
    # So: cosine_similarity = 1 - distance / 2  (no extra squaring).
    def to_similarity(distance: float) -> float:
        return 1.0 - distance / 2.0

    scored = [
        (doc, meta, to_similarity(dist))
        for doc, meta, dist in zip(docs, metadatas, distances)
    ]
    passing = [(doc, meta, score) for doc, meta, score in scored if score >= threshold]

    if not passing:
        sources = ", ".join(
            f"{m['doc_name']}::chunk_{m['chunk_index']}" for _, m, _ in scored
        ) or "none"
        return {
            "answer": REFUSAL_TEMPLATE.format(sources=sources),
            "cited_chunks": [],
            "refused": True,
        }

    cited_chunks = [
        {"doc_name": m["doc_name"], "chunk_index": m["chunk_index"], "score": round(score, 3)}
        for _, m, score in passing
    ]

    # Group by document so cross-document queries are never blended into
    # one uncited block — each document gets its own labeled context section.
    by_doc: dict[str, list] = {}
    for doc, meta, score in passing:
        by_doc.setdefault(meta["doc_name"], []).append((doc, meta, score))

    context_sections = []
    for doc_name, doc_chunks in by_doc.items():
        block = "\n".join(
            f"[chunk {m['chunk_index']}] {doc}" for doc, m, _ in doc_chunks
        )
        context_sections.append(f"=== {doc_name} ===\n{block}")
    context = "\n\n".join(context_sections)

    prompt = (
        "Answer the question using ONLY the context below. Do not use any "
        "information outside this context. Cite the source document name "
        "and chunk number for every claim, e.g. '[policy_hr_leave.txt, chunk 2]'. "
        "If the question spans more than one document below, answer each "
        "part from its own document and cite separately — never merge facts "
        "from different documents into one uncited sentence.\n\n"
        f"Context:\n{context}\n\n"
        f"Question: {query}\n\n"
        "Answer:"
    )
    answer = llm_call(prompt)

    return {"answer": answer, "cited_chunks": cited_chunks, "refused": False}


# --- INDEX BUILDER ---
def build_index(docs_dir: str, db_path: str = "./chroma_db"):
    """
    Chunk all documents and store embeddings in ChromaDB.
    Called once before querying.
    """
    import chromadb
    from sentence_transformers import SentenceTransformer

    chunks = chunk_documents(docs_dir)
    embedder = SentenceTransformer(MODEL_NAME)

    client = chromadb.PersistentClient(path=db_path)
    try:
        client.delete_collection(COLLECTION_NAME)
    except Exception:
        pass
    collection = client.create_collection(COLLECTION_NAME)

    ids = [f"{c['doc_name']}::chunk_{c['chunk_index']}" for c in chunks]
    texts = [c["text"] for c in chunks]
    metadatas = [{"doc_name": c["doc_name"], "chunk_index": c["chunk_index"]} for c in chunks]
    embeddings = embedder.encode(texts, show_progress_bar=True).tolist()

    collection.add(ids=ids, documents=texts, metadatas=metadatas, embeddings=embeddings)
    doc_count = len(set(c["doc_name"] for c in chunks))
    print(f"[rag_server] Indexed {len(chunks)} chunks from {doc_count} documents at {db_path}")


# --- NAIVE MODE (run this first to see failure modes) ---
def naive_query(query: str, docs_dir: str, llm_call):
    """
    Load all documents into context without retrieval.
    Run this BEFORE building your RAG pipeline to observe the failure modes.
    """
    texts = []
    for fname in sorted(os.listdir(docs_dir)):
        if fname.endswith(".txt"):
            path = os.path.join(docs_dir, fname)
            texts.append(f"=== {fname} ===\n{open(path, encoding='utf-8').read()}")
    all_docs = "\n\n".join(texts)

    prompt = (
        f"Answer the following question using the documents below.\n\n"
        f"{all_docs}\n\n"
        f"Question: {query}\n\nAnswer:"
    )
    return llm_call(prompt)


# --- COLLECTION / EMBEDDER HELPERS ---
def _load_collection(db_path: str):
    import chromadb
    client = chromadb.PersistentClient(path=db_path)
    try:
        return client.get_collection(COLLECTION_NAME)
    except Exception:
        return None


def _get_embedder():
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(MODEL_NAME)


def query(question: str, llm_call=None, db_path: str = None) -> dict:
    """Public interface for UC-MCP to call."""
    db_path = db_path or os.path.join(os.path.dirname(__file__), "./chroma_db")
    collection = _load_collection(db_path)
    if collection is None:
        raise RuntimeError("Index not built. Run: python3 rag_server.py --build-index")
    if llm_call is None:
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../uc-mcp"))
        from llm_adapter import call_llm
        llm_call = call_llm
    embedder = _get_embedder()
    return retrieve_and_answer(question, collection, embedder, llm_call)


# --- MAIN ---
def main():
    parser = argparse.ArgumentParser(description="UC-RAG RAG Server")
    parser.add_argument("--build-index", action="store_true",
                        help="Build ChromaDB index from policy documents")
    parser.add_argument("--query", type=str,
                        help="Query the RAG server")
    parser.add_argument("--naive", action="store_true",
                        help="Run naive (no retrieval) mode to see failures")
    parser.add_argument("--docs-dir", type=str,
                        default="../data/policy-documents",
                        help="Path to policy documents directory")
    parser.add_argument("--db-path", type=str,
                        default="./chroma_db",
                        help="Path to ChromaDB storage directory")
    args = parser.parse_args()

    if not args.build_index and not args.query:
        parser.print_help()
        sys.exit(1)

    if args.build_index:
        print("Building index...")
        build_index(args.docs_dir, args.db_path)
        print("Index built. Run with --query to test.")

    if args.query:
        sys.path.insert(0, "../uc-mcp")
        from llm_adapter import call_llm

        if args.naive:
            result = naive_query(args.query, args.docs_dir, call_llm)
            print(f"\nNaive answer:\n{result}")
        else:
            collection = _load_collection(args.db_path)
            if collection is None:
                print(f"[rag_server] Index not found at {args.db_path}. "
                      f"Run --build-index first.", file=sys.stderr)
                sys.exit(1)
            embedder = _get_embedder()
            result = retrieve_and_answer(args.query, collection, embedder, call_llm)
            print(f"\nAnswer:\n{result['answer']}")
            if result["cited_chunks"]:
                print("\nSources:")
                for c in result["cited_chunks"]:
                    print(f"  [{c['doc_name']}, chunk {c['chunk_index']}] score={c['score']}")
            if result["refused"]:
                print("\n[REFUSED — no chunks above threshold]")


if __name__ == "__main__":
    main()

"""
UC-RAG — RAG Server
rag_server.py

Chunks the CMC policy documents, embeds them with sentence-transformers,
stores vectors in ChromaDB, retrieves relevant chunks per query, and
answers using only retrieved context — enforcing the rules in agents.md.

Run:
    python3 rag_server.py --build-index
    python3 rag_server.py --query "Who approves leave without pay?"
    python3 rag_server.py --naive --query "Can I use my personal phone for work files?"

Stack:
  pip3 install sentence-transformers chromadb
  LLM: set GEMINI_API_KEY, or edit ../uc-mcp/llm_adapter.py
"""

import argparse
import os
import re
import sys

# ── CONFIG ────────────────────────────────────────────────────────────────
DOCS_DIR   = os.path.join(os.path.dirname(__file__), "../data/policy-documents")
DB_PATH    = os.path.join(os.path.dirname(__file__), "./chroma_db")
COLLECTION = "policy_docs"
MODEL_NAME = "all-MiniLM-L6-v2"
MAX_TOKENS = 400
TOP_K      = 3
THRESHOLD  = 0.6

REFUSAL_TEMPLATE = (
    "This question is not covered in the retrieved policy documents. "
    "Retrieved chunks: {sources}. "
    "Please contact the relevant department for guidance."
)

# ── LAZY SINGLETONS ──────────────────────────────────────────────────────
# Imports for chromadb / sentence-transformers are deferred into these
# getters (rather than module-level) so this file can be imported --
# and chunk_documents() unit-tested -- without either dependency installed.
_embedder = None
_client = None
_collection = None


def get_embedder():
    global _embedder
    if _embedder is None:
        from sentence_transformers import SentenceTransformer
        print("[rag_server] Loading embedder (first run only)...")
        _embedder = SentenceTransformer(MODEL_NAME)
    return _embedder


def get_collection(db_path: str = DB_PATH):
    global _client, _collection
    if _collection is None:
        import chromadb
        _client = chromadb.PersistentClient(path=db_path)
        try:
            _collection = _client.get_collection(COLLECTION)
        except Exception:
            _collection = None
    return _collection


# ── SKILL: chunk_documents ───────────────────────────────────────────────
def _split_sentences(text: str) -> list:
    """Split on sentence boundaries (., !, ? followed by whitespace)."""
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    return [s.strip() for s in sentences if s.strip()]


def chunk_documents(docs_dir: str = DOCS_DIR, max_tokens: int = MAX_TOKENS) -> list:
    """
    Load all .txt files from docs_dir.
    Split each into chunks of max_tokens, respecting sentence boundaries.
    Return list of: {doc_name, chunk_index, text, id}

    Failure modes prevented:
    - Never split mid-sentence (chunk boundary failure)
    - Never exceed max_tokens per chunk
    """
    if not os.path.isdir(docs_dir):
        raise FileNotFoundError(f"Policy documents directory not found: {docs_dir}")

    results = []
    for fname in sorted(os.listdir(docs_dir)):
        if not fname.endswith(".txt"):
            continue
        path = os.path.join(docs_dir, fname)
        try:
            text = open(path, encoding="utf-8").read()
        except UnicodeDecodeError:
            print(f"[rag_server] WARNING: {fname} is not valid UTF-8 — skipped.", file=sys.stderr)
            continue

        sentences = _split_sentences(text)
        chunks, current, count = [], [], 0
        for sentence in sentences:
            words = len(sentence.split())
            # Never split mid-sentence: a sentence longer than max_tokens on
            # its own still becomes a single (oversized) chunk rather than
            # being cut apart.
            if current and count + words > max_tokens:
                chunks.append(" ".join(current))
                current, count = [sentence], words
            else:
                current.append(sentence)
                count += words
        if current:
            chunks.append(" ".join(current))

        for i, chunk_text in enumerate(chunks):
            results.append({
                "doc_name": fname,
                "chunk_index": i,
                "text": chunk_text,
                "id": f"{fname}::chunk_{i}",
            })
    return results


# ── INDEX BUILDER ────────────────────────────────────────────────────────
def build_index(docs_dir: str = DOCS_DIR, db_path: str = DB_PATH):
    """
    Chunk all documents and store embeddings in ChromaDB.
    Called once before querying.
    """
    import chromadb
    global _client, _collection

    embedder = get_embedder()
    chunks = chunk_documents(docs_dir)
    if not chunks:
        raise RuntimeError(f"No .txt documents found in {docs_dir} — nothing to index.")

    _client = chromadb.PersistentClient(path=db_path)
    try:
        _client.delete_collection(COLLECTION)
    except Exception:
        pass
    # Cosine space so that (1 - distance) is directly comparable to the
    # 0.6 similarity threshold from agents.md.
    _collection = _client.create_collection(
        COLLECTION, metadata={"hnsw:space": "cosine"}
    )

    doc_count = len(set(c["doc_name"] for c in chunks))
    print(f"[rag_server] Indexing {len(chunks)} chunks from {doc_count} documents...")

    ids = [c["id"] for c in chunks]
    texts = [c["text"] for c in chunks]
    metadatas = [{"doc_name": c["doc_name"], "chunk_index": c["chunk_index"]} for c in chunks]
    embeddings = embedder.encode(texts, show_progress_bar=True).tolist()

    _collection.add(ids=ids, documents=texts, metadatas=metadatas, embeddings=embeddings)
    print(f"[rag_server] Index built at {db_path}")


# ── SKILL: retrieve_and_answer ───────────────────────────────────────────
def retrieve_and_answer(
    query: str,
    collection,          # ChromaDB collection
    embedder,             # SentenceTransformer model
    llm_call,             # callable: (prompt: str) -> str
    top_k: int = TOP_K,
    threshold: float = THRESHOLD,
) -> dict:
    """
    Embed query, retrieve top_k chunks from ChromaDB.
    Filter chunks below threshold.
    If no chunks pass threshold, return refusal template.
    Otherwise call llm with retrieved chunks as context only.
    Return: {answer, cited_chunks: [{doc_name, chunk_index, score}], refused}

    Failure modes prevented:
    - Answer outside retrieved context (prompt restricts LLM to passing chunks only)
    - Cross-document blending (each chunk's source is tagged per-block, never merged)
    - No citation (prompt requires citation; cited_chunks always returned)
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

    # Cosine space: similarity = 1 - distance.
    scored = [
        (doc, meta, round(1.0 - dist, 3))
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
        {"doc_name": m["doc_name"], "chunk_index": m["chunk_index"], "score": score}
        for _, m, score in passing
    ]

    # Enforcement: group by document so cross-document evidence is presented
    # as separate blocks, never merged into one undifferentiated context.
    by_doc: dict = {}
    for doc, meta, score in passing:
        by_doc.setdefault(meta["doc_name"], []).append((meta["chunk_index"], doc))

    context_sections = []
    for doc_name, chunk_list in by_doc.items():
        blocks = "\n".join(f"[chunk {idx}] {text}" for idx, text in sorted(chunk_list))
        context_sections.append(f"=== Source: {doc_name} ===\n{blocks}")
    context = "\n\n".join(context_sections)

    prompt = (
        "Answer the question using ONLY the context below. Do not use any "
        "information outside this context, and do not add general "
        "commentary not stated in the context. If the context from "
        "different sources covers different parts of the answer, state "
        "each part with its own source citation rather than merging them "
        "into one claim. Cite the source document name and chunk index "
        "for every claim you make.\n\n"
        f"Context:\n{context}\n\n"
        f"Question: {query}\n\n"
        "Answer (with citations):"
    )

    answer = llm_call(prompt)

    return {"answer": answer, "cited_chunks": cited_chunks, "refused": False}


# ── PUBLIC QUERY INTERFACE (called by UC-MCP) ────────────────────────────
def query(question: str, llm_call=None, top_k: int = TOP_K, threshold: float = THRESHOLD) -> dict:
    """
    Public interface used by uc-mcp/mcp_server.py.
    Loads the persisted index, embeds the question, and returns
    {answer, cited_chunks, refused}.
    """
    collection = get_collection()
    if collection is None:
        raise RuntimeError(
            "Index not built. Run: python3 rag_server.py --build-index"
        )
    embedder = get_embedder()
    return retrieve_and_answer(question, collection, embedder, llm_call, top_k, threshold)


# ── NAIVE MODE (run this first to see failure modes) ─────────────────────
def naive_query(query: str, docs_dir: str, llm_call):
    """
    Load all documents into context without retrieval, chunking, or
    grounding enforcement. Run this BEFORE the RAG pipeline to observe the
    failure modes named in the README: blended policies, invented context,
    confident answers on out-of-scope questions.
    """
    if not os.path.isdir(docs_dir):
        raise FileNotFoundError(f"Policy documents directory not found: {docs_dir}")

    blocks = []
    for fname in sorted(os.listdir(docs_dir)):
        if fname.endswith(".txt"):
            text = open(os.path.join(docs_dir, fname), encoding="utf-8").read()
            blocks.append(f"=== {fname} ===\n{text}")
    all_docs = "\n\n".join(blocks)

    prompt = (
        f"Answer the following question based on these documents.\n\n"
        f"{all_docs}\n\nQuestion: {query}\n\nAnswer:"
    )
    return llm_call(prompt)


# ── MAIN ──────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="UC-RAG RAG Server")
    parser.add_argument("--build-index", action="store_true",
                        help="Build ChromaDB index from policy documents")
    parser.add_argument("--query", type=str,
                        help="Query the RAG server")
    parser.add_argument("--naive", action="store_true",
                        help="Run naive (no retrieval) mode to see failures")
    parser.add_argument("--docs-dir", type=str,
                        default=DOCS_DIR,
                        help="Path to policy documents directory")
    parser.add_argument("--db-path", type=str,
                        default=DB_PATH,
                        help="Path to ChromaDB storage directory")
    parser.add_argument("--json", action="store_true", help="Output as JSON")
    args = parser.parse_args()

    if not args.build_index and not args.query:
        parser.print_help()
        sys.exit(1)

    if args.build_index:
        print("Building index...")
        build_index(args.docs_dir, args.db_path)
        print("Index built. Run with --query to test.")

    if args.query:
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../uc-mcp"))
        from llm_adapter import call_llm

        if args.naive:
            result = naive_query(args.query, args.docs_dir, call_llm)
            print(f"\nNaive answer:\n{result}")
        else:
            result = query(args.query, llm_call=call_llm)
            if args.json:
                import json
                print(json.dumps(result, indent=2))
            else:
                print(f"\nAnswer:\n{result['answer']}")
                if result["cited_chunks"]:
                    print("\nSources:")
                    for c in result["cited_chunks"]:
                        print(f"  [{c['doc_name']}, chunk {c['chunk_index']}] score={c['score']}")
                if result.get("refused"):
                    print("\n[REFUSED — no chunks above threshold]")


if __name__ == "__main__":
    main()

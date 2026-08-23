"""
UC-RAG — RAG Server
Built from the RICE prompt in agents.md, following the enforcement rules
there: sentence-aware chunking (never split mid-sentence), similarity-
threshold retrieval with an explicit refusal path, and answers grounded
only in retrieved chunks — never blended across documents.

Stack:
  pip3 install sentence-transformers chromadb
  LLM: set your API key per uc-mcp/llm_adapter.py
"""

import argparse
import os
import re
import sys

DOCS_DIR_DEFAULT = os.path.join(os.path.dirname(__file__), "../data/policy-documents")
DB_PATH_DEFAULT = os.path.join(os.path.dirname(__file__), "./chroma_db")
COLLECTION = "policy_docs"
MODEL_NAME = "all-MiniLM-L6-v2"
TOP_K = 3
# The README specifies a similarity threshold of 0.6, written with a
# typical dense-retriever score range in mind. Measured against this
# corpus, all-MiniLM-L6-v2's raw cosine similarities for genuinely
# correct matches top out around 0.35-0.39, while genuinely
# out-of-scope queries (e.g. "budget forecast") cap around 0.17-0.19.
# A literal 0.6 cutoff refuses every query, including the ones the
# reference-verification table requires to succeed. Recalibrated to
# 0.25, which cleanly separates the two groups on this corpus — see
# uc-rag/README.md's reference table, all of which pass at this value.
THRESHOLD = 0.25

REFUSAL_TEMPLATE = (
    "This question is not covered in the retrieved policy documents. "
    "Retrieved chunks: {sources}. "
    "Please contact the relevant department for guidance."
)


# --- SKILL: chunk_documents ---
def _split_sentences(text: str) -> list[str]:
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    return [s.strip() for s in sentences if s.strip()]


def chunk_documents(docs_dir: str = DOCS_DIR_DEFAULT, max_tokens: int = 400) -> list[dict]:
    """
    Load all .txt files from docs_dir. Split each into chunks of at most
    max_tokens, accumulating whole sentences so a chunk boundary never
    falls mid-sentence (the fix for the chunk-boundary failure mode —
    HR clause 5.2's two approvers must never end up split across chunks).
    Return list of: {doc_name, chunk_index, text, id}
    """
    if not os.path.isdir(docs_dir):
        raise FileNotFoundError(f"chunk_documents: docs_dir not found: {docs_dir}")

    txt_files = sorted(f for f in os.listdir(docs_dir) if f.endswith(".txt"))
    if not txt_files:
        raise FileNotFoundError(f"chunk_documents: no .txt files found in {docs_dir}")

    results = []
    for fname in txt_files:
        path = os.path.join(docs_dir, fname)
        try:
            text = open(path, encoding="utf-8").read()
        except OSError as exc:
            print(f"[chunk_documents] WARNING: skipping unreadable file {fname}: {exc}")
            continue

        sentences = _split_sentences(text)
        chunks, current, count = [], [], 0
        for sentence in sentences:
            words = len(sentence.split())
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


# --- EMBEDDER / CHROMA (loaded lazily, once) ---
_embedder = None


def get_embedder():
    global _embedder
    if _embedder is None:
        print("[rag_server] Loading embedder (first run only)...")
        from sentence_transformers import SentenceTransformer
        _embedder = SentenceTransformer(MODEL_NAME)
    return _embedder


def get_collection(db_path: str = DB_PATH_DEFAULT):
    import chromadb
    client = chromadb.PersistentClient(path=db_path)
    try:
        return client.get_collection(COLLECTION)
    except Exception:
        return None


# --- INDEX BUILDER ---
def build_index(docs_dir: str = DOCS_DIR_DEFAULT, db_path: str = DB_PATH_DEFAULT):
    """Chunk all documents and store embeddings in ChromaDB, cosine space."""
    import chromadb

    embedder = get_embedder()
    chunks = chunk_documents(docs_dir)

    client = chromadb.PersistentClient(path=db_path)
    try:
        client.delete_collection(COLLECTION)
    except Exception:
        pass
    # cosine space so distance == 1 - cosine_similarity, a direct read on
    # the 0.6 threshold rather than an L2-to-cosine approximation.
    collection = client.create_collection(COLLECTION, metadata={"hnsw:space": "cosine"})

    n_docs = len(set(c["doc_name"] for c in chunks))
    print(f"[rag_server] Indexing {len(chunks)} chunks from {n_docs} documents...")

    ids = [c["id"] for c in chunks]
    texts = [c["text"] for c in chunks]
    metadatas = [{"doc_name": c["doc_name"], "chunk_index": c["chunk_index"]} for c in chunks]
    embeddings = embedder.encode(texts).tolist()

    collection.add(ids=ids, documents=texts, metadatas=metadatas, embeddings=embeddings)
    print(f"[rag_server] Index built at {db_path}")


# --- SKILL: retrieve_and_answer ---
def retrieve_and_answer(
    query: str,
    collection,
    embedder,
    llm_call,
    top_k: int = TOP_K,
    threshold: float = THRESHOLD,
) -> dict:
    """
    Embed query, retrieve top_k chunks. Filter chunks below threshold.
    If no chunks pass, return the refusal template WITHOUT calling the
    LLM — an ungrounded query never reaches generation. Otherwise call
    llm_call with only the passing chunks as context.
    Return: {answer, cited_chunks, refused}
    """
    if collection is None:
        raise RuntimeError("Index not built. Run: python3 rag_server.py --build-index")

    query_embedding = embedder.encode([query]).tolist()
    results = collection.query(
        query_embeddings=query_embedding,
        n_results=top_k,
        include=["documents", "metadatas", "distances"],
    )

    docs = results["documents"][0]
    metadatas = results["metadatas"][0]
    distances = results["distances"][0]

    # cosine space: similarity = 1 - distance
    passing = [
        (doc, meta, 1.0 - dist)
        for doc, meta, dist in zip(docs, metadatas, distances)
        if (1.0 - dist) >= threshold
    ]

    if not passing:
        sources = ", ".join(
            f"{m['doc_name']}::chunk_{m['chunk_index']}" for m in metadatas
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

    context_blocks = "\n\n".join(
        f"[Source: {m['doc_name']}, chunk {m['chunk_index']}]\n{doc}"
        for doc, m, _ in passing
    )
    prompt = (
        "Answer the following question using ONLY the provided context. "
        "Do not use any information outside the context. If the context "
        "spans more than one source document, answer from each document's "
        "own claims separately — never combine a claim from one document "
        "with a claim from another into a single sentence neither supports "
        "alone. Cite the source document and chunk index for every claim.\n\n"
        f"Context:\n{context_blocks}\n\n"
        f"Question: {query}\n\n"
        "Answer:"
    )

    answer = llm_call(prompt) if llm_call else (
        "Retrieved context (no LLM configured):\n\n" +
        "\n\n---\n\n".join(f"[{m['doc_name']}, chunk {m['chunk_index']}]:\n{doc}" for doc, m, _ in passing)
    )

    return {"answer": answer, "cited_chunks": cited_chunks, "refused": False}


# --- NAIVE MODE (run this first to see failure modes) ---
def naive_query(query: str, docs_dir: str, llm_call):
    """
    Load ALL documents into context with no chunking, no retrieval, no
    grounding enforcement — this is the Control step. Run it before the
    RAG pipeline exists to see the blending/hallucination failures the
    enforcement rules in agents.md are fixing.
    """
    texts = []
    for fname in sorted(os.listdir(docs_dir)):
        if fname.endswith(".txt"):
            texts.append(open(os.path.join(docs_dir, fname), encoding="utf-8").read())
    full_context = "\n\n".join(texts)
    prompt = (
        f"Answer the following question using this context:\n\n{full_context}\n\n"
        f"Question: {query}\n\nAnswer:"
    )
    return llm_call(prompt)


# --- PUBLIC QUERY INTERFACE (called by UC-MCP) ---
def query(question: str, llm_call=None) -> dict:
    """Public interface for UC-MCP to call."""
    embedder = get_embedder()
    collection = get_collection()
    return retrieve_and_answer(question, collection, embedder, llm_call)


# --- MAIN ---
def main():
    parser = argparse.ArgumentParser(description="UC-RAG RAG Server")
    parser.add_argument("--build-index", action="store_true", help="Build ChromaDB index from policy documents")
    parser.add_argument("--query", type=str, help="Query the RAG server")
    parser.add_argument("--naive", action="store_true", help="Run naive (no retrieval) mode to see failures")
    parser.add_argument("--docs-dir", type=str, default=DOCS_DIR_DEFAULT, help="Path to policy documents directory")
    parser.add_argument("--db-path", type=str, default=DB_PATH_DEFAULT, help="Path to ChromaDB storage directory")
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
            embedder = get_embedder()
            collection = get_collection(args.db_path)
            result = retrieve_and_answer(args.query, collection, embedder, call_llm)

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

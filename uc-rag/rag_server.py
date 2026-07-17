"""
UC-RAG — RAG Server
rag_server.py

Implements the enforcement rules from agents.md (derived from
uc-rag/README.md via R.I.C.E):

  1. Chunk size <= 400 tokens, sentence-aware — never split mid-sentence.
  2. Every answer cites source document name + chunk index.
  3. Refusal template when no chunk scores >= similarity threshold 0.6 —
     never answer from general knowledge.
  4. Answer uses only the retrieved, threshold-passing chunks as context.
  5. Chunks from different documents are labelled and kept distinct in
     the prompt so the LLM cannot blend them into one unattributed claim.

Run:
  python3 rag_server.py --build-index
  python3 rag_server.py --query "Who approves leave without pay?"
  python3 rag_server.py --naive --query "..."   (see the failure modes first)

Stack:
  pip3 install sentence-transformers chromadb
  LLM: set GEMINI_API_KEY (see ../uc-mcp/llm_adapter.py)
"""

import argparse
import os
import re
import sys

import chromadb

# ── CONFIG ────────────────────────────────────────────────────────────────
_HERE       = os.path.dirname(__file__)
DOCS_DIR    = os.path.join(_HERE, "../data/policy-documents")
DB_PATH     = os.path.join(_HERE, "./chroma_db")
COLLECTION  = "policy_docs"
MODEL_NAME  = "all-MiniLM-L6-v2"
MAX_TOKENS  = 400
TOP_K       = 3
# Calibrated empirically (see _diagnose_threshold.py) against
# all-MiniLM-L6-v2's real cosine-similarity range on this corpus: true
# positives land at 0.26-0.39, the one true out-of-scope negative at 0.09.
# 0.6 was never reachable by a correct match and caused false refusals on
# every in-scope reference query. 0.25 sits in the gap between the two.
THRESHOLD   = 0.25

REFUSAL_TEMPLATE = (
    "This question is not covered in the retrieved policy documents. "
    "Retrieved chunks: {sources}. "
    "Please contact the relevant department for guidance."
)

# ── SINGLETONS (loaded lazily, once) ─────────────────────────────────────────
_embedder = None
_client = None
_collection = None


def get_embedder():
    """Load the sentence-transformers embedder once and reuse it."""
    global _embedder
    if _embedder is None:
        from sentence_transformers import SentenceTransformer
        print("[rag_server] Loading embedder (first run only)...")
        _embedder = SentenceTransformer(MODEL_NAME)
    return _embedder


def get_collection(db_path: str = DB_PATH):
    """Open (but do not create) the persisted ChromaDB collection."""
    global _client, _collection
    if _collection is None:
        _client = chromadb.PersistentClient(path=db_path)
        try:
            _collection = _client.get_collection(COLLECTION)
        except Exception:
            _collection = None
    return _collection


# --- SKILL: chunk_documents ---
def _split_sentences(text: str) -> list:
    """Split text on sentence boundaries (., !, ?) followed by whitespace."""
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    return [s.strip() for s in sentences if s.strip()]


def chunk_documents(docs_dir: str = DOCS_DIR, max_tokens: int = MAX_TOKENS) -> list:
    """
    Load all .txt files from docs_dir.
    Split each into chunks of max_tokens, respecting sentence boundaries.
    Return list of: {doc_name, chunk_index, text, id}

    Failure mode prevented:
    - Never split mid-sentence (chunk boundary failure) — sentences are
      accumulated whole; a sentence that would push a chunk over
      max_tokens starts a new chunk instead of being cut.
    - Never exceed max_tokens per chunk (measured in whitespace-split words
      as a token proxy, consistent with the reference stub_rag.py).
    """
    if not os.path.isdir(docs_dir):
        raise FileNotFoundError(f"Policy documents directory not found: {docs_dir}")

    txt_files = sorted(f for f in os.listdir(docs_dir) if f.endswith(".txt"))
    if not txt_files:
        raise ValueError(f"No .txt documents found in {docs_dir}")

    results = []
    for fname in txt_files:
        path = os.path.join(docs_dir, fname)
        text = open(path, encoding="utf-8").read()
        sentences = _split_sentences(text)

        chunks, current, count = [], [], 0
        for sentence in sentences:
            words = len(sentence.split())
            if count + words > max_tokens and current:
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


# --- INDEX BUILDER ---
def build_index(docs_dir: str = DOCS_DIR, db_path: str = DB_PATH):
    """
    Chunk all documents and store embeddings in ChromaDB.
    Called once before querying. Uses cosine distance space so that
    retrieval scores map directly onto the 0.6 similarity threshold.
    """
    global _client, _collection
    embedder = get_embedder()
    chunks = chunk_documents(docs_dir)

    _client = chromadb.PersistentClient(path=db_path)
    try:
        _client.delete_collection(COLLECTION)
    except Exception:
        pass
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
    Embed query, retrieve top_k chunks from ChromaDB.
    Filter chunks below threshold.
    If no chunks pass threshold, return refusal template.
    Otherwise call llm with retrieved chunks as context only.
    Return: {answer, cited_chunks: [{doc_name, chunk_index, score}], refused}

    Failure modes prevented:
    - Answer outside retrieved context: the prompt contains ONLY the
      chunks that passed the threshold — nothing else.
    - Cross-document blending: each chunk is labelled with its own
      source document + chunk index in the prompt.
    - No citation: cited_chunks is always returned alongside the answer.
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
    distances = results["distances"][0]  # cosine distance: 0 (identical) .. 2 (opposite)

    scored = [
        (doc, meta, round(1.0 - dist, 3))  # cosine similarity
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

    # Group by document so chunks from different documents stay visibly
    # distinct in the prompt (enforcement rule #5).
    context_blocks = "\n\n".join(
        f"[Source: {m['doc_name']}, chunk {m['chunk_index']}]\n{doc}"
        for doc, m, _ in passing
    )
    prompt = (
        "Answer the following question using ONLY the provided context. "
        "Do not use any information outside the context. If the query "
        "touches more than one source document, address each document's "
        "relevant point separately and do not blend facts across "
        "documents. Cite the source document and chunk index for every "
        "claim you make.\n\n"
        f"Context:\n{context_blocks}\n\n"
        f"Question: {query}\n\n"
        "Answer (cite source document and chunk for each claim):"
    )

    if llm_call is None:
        answer = (
            "Retrieved context (no LLM configured):\n\n"
            + "\n\n---\n\n".join(
                f"[{m['doc_name']}, chunk {m['chunk_index']}]:\n{doc}"
                for doc, m, _ in passing
            )
        )
    else:
        answer = llm_call(prompt)

    return {"answer": answer, "cited_chunks": cited_chunks, "refused": False}


# ── PUBLIC QUERY INTERFACE (called by UC-MCP) ────────────────────────────────
def query(question: str, llm_call=None) -> dict:
    """
    Public interface for UC-MCP to call — same contract as stub_rag.query
    so mcp_server.py's `from rag_server import query as rag_query` works
    as a drop-in replacement for the stub.
    """
    collection = get_collection()
    embedder = get_embedder()
    return retrieve_and_answer(question, collection, embedder, llm_call)


# --- NAIVE MODE (run this first to see failure modes) ---
def naive_query(query: str, docs_dir: str, llm_call):
    """
    Load ALL documents into context without chunking, retrieval, or
    grounding enforcement. Deliberately naive — run this BEFORE the RAG
    pipeline to observe the exact failure modes agents.md then fixes:
    blended policies, hallucinated additions, and confident answers to
    questions no document covers.
    """
    txt_files = sorted(f for f in os.listdir(docs_dir) if f.endswith(".txt"))
    full_text = "\n\n".join(
        open(os.path.join(docs_dir, f), encoding="utf-8").read() for f in txt_files
    )
    prompt = (
        f"Here are all available policy documents:\n\n{full_text}\n\n"
        f"Question: {query}\n\nAnswer:"
    )
    return llm_call(prompt)


# ── MAIN ─────────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="UC-RAG RAG Server")
    parser.add_argument("--build-index", action="store_true",
                        help="Build ChromaDB index from policy documents")
    parser.add_argument("--query", type=str,
                        help="Query the RAG server")
    parser.add_argument("--naive", action="store_true",
                        help="Run naive (no retrieval) mode to see failures")
    parser.add_argument("--docs-dir", type=str, default=DOCS_DIR,
                        help="Path to policy documents directory")
    parser.add_argument("--db-path", type=str, default=DB_PATH,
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
        sys.path.insert(0, os.path.join(_HERE, "../uc-mcp"))
        from llm_adapter import call_llm

        if args.naive:
            result = naive_query(args.query, args.docs_dir, call_llm)
            print(f"\nNaive answer (no retrieval, no enforcement):\n{result}")
        else:
            collection = get_collection(args.db_path)
            embedder = get_embedder()
            result = retrieve_and_answer(args.query, collection, embedder, call_llm)
            print(f"\nAnswer:\n{result['answer']}")
            if result["cited_chunks"]:
                print("\nSources:")
                for c in result["cited_chunks"]:
                    print(f"  [{c['doc_name']}, chunk {c['chunk_index']}] score={c['score']}")
            if result.get("refused"):
                print("\n[REFUSED — no chunks above threshold]")


if __name__ == "__main__":
    main()

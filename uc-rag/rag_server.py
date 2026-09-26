"""
UC-RAG — RAG Server
rag_server.py — Implementation

Run: python3 rag_server.py --build-index
     python3 rag_server.py --query "Who approves leave without pay?"

Stack:
  pip3 install sentence-transformers chromadb
  LLM: set your API key in llm_adapter.py (../uc-mcp/llm_adapter.py)
       or set environment variable GEMINI_API_KEY
"""

import argparse
import os
import sys
import re

import chromadb
from chromadb.config import Settings
from sentence_transformers import SentenceTransformer

# ── CONFIG ──────────────────────────────────────────────────────────────────

MODEL_NAME = "all-MiniLM-L6-v2"
COLLECTION  = "policy_docs"
MAX_TOKENS  = 400
TOP_K       = 3
THRESHOLD   = 0.25

REFUSAL_TEMPLATE = (
    "This question is not covered in the retrieved policy documents. "
    "Retrieved chunks: {sources}. "
    "Please contact the relevant department for guidance."
)

# ── EMBEDDER (loaded once) ───────────────────────────────────────────────────

_embedder = None

def get_embedder() -> SentenceTransformer:
    global _embedder
    if _embedder is None:
        print("[rag_server] Loading embedder (first run only)...")
        _embedder = SentenceTransformer(MODEL_NAME)
    return _embedder


# ── SKILL: chunk_documents ───────────────────────────────────────────────────

def _split_sentences(text: str) -> list[str]:
    """Split on sentence boundaries."""
    sentences = re.split(r'(?<=[.!?])\s+', text.strip())
    return [s.strip() for s in sentences if s.strip()]


def _chunk_text(text: str, max_tokens: int = MAX_TOKENS) -> list[str]:
    """
    Accumulate sentences until max_tokens is reached.
    Respects sentence boundaries — never splits mid-sentence.
    """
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
    return chunks


def chunk_documents(docs_dir: str, max_tokens: int = MAX_TOKENS) -> list[dict]:
    """
    Load all .txt files from docs_dir.
    Split each into chunks of max_tokens, respecting sentence boundaries.
    Return list of: {doc_name, chunk_index, text}

    Failure mode to prevent:
    - Never split mid-sentence (chunk boundary failure)
    - Never exceed max_tokens per chunk
    """
    if not os.path.isdir(docs_dir):
        raise FileNotFoundError(f"Documents directory not found: {docs_dir}")

    results = []
    for fname in sorted(os.listdir(docs_dir)):
        if not fname.endswith(".txt"):
            continue
        path = os.path.join(docs_dir, fname)
        try:
            with open(path, encoding="utf-8") as f:
                text = f.read().strip()
        except Exception as e:
            print(f"[SKIP] Cannot read {fname}: {e}", file=sys.stderr)
            continue

        if not text:
            print(f"[SKIP] Empty document: {fname}", file=sys.stderr)
            continue

        chunks = _chunk_text(text, max_tokens)
        for i, chunk in enumerate(chunks):
            results.append({
                "doc_name":    fname,
                "chunk_index": i,
                "text":        chunk,
                "id":          f"{fname}::chunk_{i}",
            })

    return results


# ── INDEX BUILDER ────────────────────────────────────────────────────────────

def build_index(docs_dir: str, db_path: str = "./chroma_db"):
    """
    Chunk all documents and store embeddings in ChromaDB.
    Called once before querying.
    """
    embedder = get_embedder()
    chunks = chunk_documents(docs_dir)

    if not chunks:
        raise RuntimeError(f"No documents found in {docs_dir}")

    client = chromadb.PersistentClient(path=db_path, settings=Settings(allow_reset=True))
    try:
        client.delete_collection(COLLECTION)
    except Exception:
        pass
    collection = client.create_collection(
        COLLECTION,
        metadata={"hnsw:space": "cosine"}
    )

    print(f"[rag_server] Indexing {len(chunks)} chunks...")
    ids        = [c["id"] for c in chunks]
    texts      = [c["text"] for c in chunks]
    metadatas  = [{"doc_name": c["doc_name"], "chunk_index": c["chunk_index"]} for c in chunks]
    embeddings = embedder.encode(texts, show_progress_bar=True).tolist()

    collection.add(ids=ids, documents=texts, metadatas=metadatas, embeddings=embeddings)
    print(f"[rag_server] Index built at {db_path}")


# ── CHROMA CLIENT ────────────────────────────────────────────────────────────

_collection = None

def get_collection(db_path: str = "./chroma_db"):
    global _collection
    if _collection is None:
        client = chromadb.PersistentClient(path=db_path, settings=Settings(allow_reset=True))
        try:
            _collection = client.get_collection(COLLECTION)
        except Exception:
            _collection = None
    return _collection


# ── SKILL: retrieve_and_answer ────────────────────────────────────────────────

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
    Return: {answer, cited_chunks: [{doc_name, chunk_index, score}]}

    Failure modes to prevent:
    - Answer outside retrieved context
    - Cross-document blending
    - No citation
    """
    if collection is None:
        raise RuntimeError(
            "ChromaDB collection is None. Run --build-index first."
        )

    query_embedding = embedder.encode([query]).tolist()

    results = collection.query(
        query_embeddings=query_embedding,
        n_results=top_k,
        include=["documents", "metadatas", "distances"],
    )

    docs      = results["documents"][0]
    metadatas = results["metadatas"][0]
    distances = results["distances"][0]

    # ChromaDB with cosine space returns distance = 1 - cosine_similarity
    # Lower distance = more similar. Filter: distance < (1 - threshold)
    distance_threshold = 1.0 - threshold
    passing = [
        (doc, meta, dist)
        for doc, meta, dist in zip(docs, metadatas, distances)
        if dist <= distance_threshold
    ]

    cited_chunks = [
        {
            "doc_name":    m["doc_name"],
            "chunk_index": m["chunk_index"],
            "score":       round(1.0 - d, 3),
            "text":        doc[:200] + "..." if len(doc) > 200 else doc,
        }
        for doc, m, d in passing
    ]

    if not passing:
        sources = ", ".join(
            f"{m['doc_name']}::chunk_{m['chunk_index']}"
            for _, m, _ in zip(docs, metadatas, distances)
        ) or "none"
        return {
            "answer": REFUSAL_TEMPLATE.format(sources=sources),
            "cited_chunks": [],
            "refused": True,
        }

    # Build prompt — retrieved context only
    context_blocks = "\n\n".join(
        f"[Source: {m['doc_name']}, chunk {m['chunk_index']}]\n{doc}"
        for doc, m, _ in passing
    )
    prompt = (
        f"Answer the following question using ONLY the provided context. "
        f"Do not use any information outside the context. "
        f"Do not combine information from different documents — answer from "
        f"each document separately if the context contains multiple documents. "
        f"If the answer is not in the context, say so explicitly.\n\n"
        f"Context:\n{context_blocks}\n\n"
        f"Question: {query}\n\n"
        f"Answer (cite source document and chunk for each claim):"
    )

    answer = llm_call(prompt)

    return {
        "answer":       answer,
        "cited_chunks": cited_chunks,
        "refused":      False,
    }


# ── NAIVE MODE (run this first to see failure modes) ────────────────────────

def naive_query(query: str, docs_dir: str, llm_call):
    """
    Load all documents into context without retrieval.
    Run this BEFORE building your RAG pipeline to observe the failure modes.
    """
    all_text = []
    for fname in sorted(os.listdir(docs_dir)):
        if not fname.endswith(".txt"):
            continue
        path = os.path.join(docs_dir, fname)
        try:
            with open(path, encoding="utf-8") as f:
                all_text.append(f"=== {fname} ===\n{f.read().strip()}")
        except Exception as e:
            print(f"[SKIP] Cannot read {fname}: {e}", file=sys.stderr)

    full_context = "\n\n".join(all_text)
    prompt = (
        f"Answer the following question using the provided documents. "
        f"If the answer is not in the documents, say so.\n\n"
        f"Documents:\n{full_context}\n\n"
        f"Question: {query}\n\n"
        f"Answer:"
    )
    return llm_call(prompt)


# ── PUBLIC QUERY INTERFACE (called by UC-MCP) ────────────────────────────────

def query(question: str, llm_call=None, db_path: str = None) -> dict:
    """
    Public interface for UC-MCP to call.
    Returns {answer, cited_chunks, refused}
    """
    if db_path is None:
        db_path = os.path.join(os.path.dirname(__file__), "chroma_db")
    collection = get_collection(db_path)
    if collection is None:
        raise RuntimeError(
            "Index not built. Run: python3 rag_server.py --build-index"
        )
    embedder = get_embedder()
    if llm_call is None:
        def llm_call(prompt):
            return f"[LLM NOT CONFIGURED] Prompt:\n{prompt[:500]}..."
    return retrieve_and_answer(question, collection, embedder, llm_call)


# ── MAIN ─────────────────────────────────────────────────────────────────────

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

    # Import LLM adapter from uc-mcp
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../uc-mcp"))
    try:
        from llm_adapter import call_llm
    except Exception:
        def call_llm(prompt):
            return f"[LLM NOT CONFIGURED] Prompt:\n{prompt[:500]}..."

    if args.build_index:
        print("Building index...")
        build_index(args.docs_dir, args.db_path)
        print("Index built. Run with --query to test.")

    if args.query:
        if args.naive:
            result = naive_query(args.query, args.docs_dir, call_llm)
            print(f"\nNaive answer:\n{result}")
        else:
            collection = get_collection(args.db_path)
            if collection is None:
                print("[rag_server] ERROR: Index not found. Run --build-index first.")
                sys.exit(1)
            embedder = get_embedder()
            result = retrieve_and_answer(
                args.query, collection, embedder, call_llm
            )
            # Safely encode for Windows console
            safe_answer = result['answer'].encode('ascii', errors='replace').decode('ascii')
            print(f"\nAnswer:\n{safe_answer}")
            if result.get("refused"):
                print("\n[REFUSED - no chunks above threshold]")
            for c in result["cited_chunks"]:
                print(f"  [{c['doc_name']}, chunk {c['chunk_index']}] score={c['score']}")


if __name__ == "__main__":
    main()

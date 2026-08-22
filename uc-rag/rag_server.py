"""
UC-RAG — RAG Server
Build this using your AI coding tool:
1. Share the contents of agents.md, skills.md, and uc-rag/README.md
2. Ask the AI to implement this file following the enforcement rules
   in agents.md and the skill definitions in skills.md
3. Run with: python3 uc-rag/rag_server.py --build-index
4. Then:      python3 uc-rag/rag_server.py --query "your question here"

Stack:
  pip3 install sentence-transformers chromadb
  LLM: set your API key in llm_adapter.py (../uc-mcp/llm_adapter.py)
       or set environment variable GEMINI_API_KEY
"""

import argparse
import os
import sys
import json

import chromadb
from chromadb.config import Settings as ChromaSettings
from sentence_transformers import SentenceTransformer

# ──────────────────────────────────────────────────────────────────────
# CONFIG
# ──────────────────────────────────────────────────────────────────────
DOCS_DIR     = os.path.join(os.path.dirname(__file__), "../data/policy-documents")
DB_PATH      = os.path.join(os.path.dirname(__file__), "./chroma_db")
COLLECTION   = "policy_docs"
MODEL_NAME   = "all-MiniLM-L6-v2"
MAX_TOKENS   = 400
TOP_K        = 3
THRESHOLD    = 0.6

# ──────────────────────────────────────────────────────────────────────
# EMBEDDER (loaded once, reused)
# ──────────────────────────────────────────────────────────────────────
_embedder = None
def get_embedder():
    global _embedder
    if _embedder is None:
        print("[rag_server] Loading embedder (first run only)...")
        _embedder = SentenceTransformer(MODEL_NAME)
    return _embedder

# ──────────────────────────────────────────────────────────────────────
# CHROMA CLIENT / COLLECTION (lazy init)
# ──────────────────────────────────────────────────────────────────────
_client = None
_collection = None
def get_collection():
    global _client, _collection
    if _collection is None:
        _client = chromadb.PersistentClient(path=DB_PATH)
        try:
            _collection = _client.get_collection(COLLECTION)
        except Exception:
            _collection = _client.create_collection(
                COLLECTION, metadata={"hnsw:space": "cosine"}
            )
    return _collection

# ──────────────────────────────────────────────────────────────────────
# UTIL: sentence splitter (never mid-sentence)
# ──────────────────────────────────────────────────────────────────────
import re
def _split_sentences(text: str) -> list[str]:
    """Split on sentence boundaries using .!? followed by whitespace."""
    sentences = re.split(r'(?<=[.!?])\s+', text.strip())
    return [s.strip() for s in sentences if s.strip()]

def _chunk_text(sentences: list[str], max_tokens: int = MAX_TOKENS) -> list[str]:
    """
    Accumulate sentences until max_tokens (approx word count) is reached.
    Never splits mid-sentence.
    """
    chunks, current, count = [], [], 0
    for sentence in sentences:
        w = len(sentence.split())
        if count + w > max_tokens and current:
            chunks.append(" ".join(current))
            current, count = [sentence], w
        else:
            current.append(sentence)
            count += w
    if current:
        chunks.append(" ".join(current))
    return chunks

# ──────────────────────────────────────────────────────────────────────
# SKILL: chunk_documents
# ──────────────────────────────────────────────────────────────────────
def chunk_documents(docs_dir: str = DOCS_DIR) -> list[dict]:
    """
    Load all .txt files from docs_dir.
    Split each into sentence-aware chunks of max MAX_TOKENS.
    Return list of: {doc_name, chunk_index, text, id}
    """
    results = []
    for fname in sorted(os.listdir(docs_dir)):
        if not fname.endswith(".txt"):
            continue
        path = os.path.join(docs_dir, fname)
        text = open(path, encoding="utf-8").read()
        sentences = _split_sentences(text)
        chunks = _chunk_text(sentences)
        for i, chunk in enumerate(chunks):
            results.append({
                "doc_name":    fname,
                "chunk_index": i,
                "text":        chunk,
                "id":          f"{fname}::chunk_{i}",
            })
    print(f"[rag_server] chunk_documents: {len(results)} chunks from {len(set(c['doc_name'] for c in results))} documents")
    return results

# ──────────────────────────────────────────────────────────────────────
# SKILL: build_index
# ──────────────────────────────────────────────────────────────────────
def build_index(docs_dir: str = DOCS_DIR, db_path: str = DB_PATH):
    """
    Chunk all documents and store embeddings in ChromaDB.
    Called once before querying.
    """
    global _client, _collection
    # Ensure the persistent client exists before touching collections
    _client = chromadb.PersistentClient(path=db_path)
    # Delete existing collection to guarantee a clean rebuild
    try:
        _client.delete_collection(COLLECTION)
    except Exception:
        pass

    _collection = _client.create_collection(
        COLLECTION, metadata={"hnsw:space": "cosine"}
    )

    embedder = get_embedder()
    chunks = chunk_documents(docs_dir)

    print(f"[rag_server] Indexing {len(chunks)} chunks...")
    ids        = [c["id"]           for c in chunks]
    texts      = [c["text"]       for c in chunks]
    metadatas  = [{"doc_name": c["doc_name"], "chunk_index": c["chunk_index"]} for c in chunks]
    embeddings = embedder.encode(texts, show_progress_bar=True).tolist()

    _collection.add(ids=ids, documents=texts, metadatas=metadatas, embeddings=embeddings)
    print(f"[rag_server] Index built at {db_path} (collection: {COLLECTION})")

# ──────────────────────────────────────────────────────────────────────
# SKILL: retrieve_and_answer
# ──────────────────────────────────────────────────────────────────────
def retrieve_and_answer(
    query: str,
    collection,
    embedder,
    llm_call,
    top_k: int = TOP_K,
    threshold: float = THRESHOLD,
) -> dict:
    """
    Embed query, retrieve top_k chunks from ChromaDB by cosine similarity.
    Filter chunks below threshold.
    If no chunks pass — return refusal template.
    Otherwise call llm with retrieved chunks as context ONLY.
    Return: {answer, cited_chunks: [{doc_name, chunk_index, score, text}], refused: bool}
    """
    query_emb = embedder.encode([query]).tolist()

    results = collection.query(
        query_embeddings=query_emb,
        n_results=top_k,
        include=["documents", "metadatas", "distances"],
    )

    docs      = results["documents"][0]
    metadatas = results["metadatas"][0]
    distances = results["distances"][0]

    # Collection uses cosine space: ChromaDB distance d = 1 - cosine_similarity.
    # README scoring: score = 1 - d/2; filter keeps chunks with distance <= (1-threshold)*2.
    distance_threshold = (1.0 - threshold) * 2.0
    passing = [
        (doc, meta, dist)
        for doc, meta, dist in zip(docs, metadatas, distances)
        if dist <= distance_threshold
    ]

    cited_chunks = [
        {
            "doc_name":    m["doc_name"],
            "chunk_index": m["chunk_index"],
            "score":       round(1.0 - d / 2.0, 3),
            "text":        doc[:200] + ("..." if len(doc) > 200 else ""),
        }
        for doc, m, d in passing
    ]

    if not passing:
        sources = ", ".join(
            f"{m['doc_name']}::chunk_{m['chunk_index']}"
            for _, m, _ in zip(docs, metadatas, distances)
        ) or "none"
        return {
            "answer": (
                f"This question is not covered in the retrieved policy documents. "
                f"Retrieved chunks: {sources}. "
                f"Please contact the relevant department for guidance."
            ),
            "cited_chunks": [],
            "refused":      True,
        }

    def _answer_group(query, group, llm_call):
        """Build a context-only prompt for one document's chunks and call the LLM."""
        context_blocks = "\n\n".join(
            f"[Source: {m['doc_name']}, chunk {m['chunk_index']}]\n{doc}"
            for doc, m, _ in group
        )
        prompt = (
            f"Answer the following question using ONLY the provided context. "
            f"Do not use any information outside the context. "
            f"If the answer is not in the context, say so explicitly.\n\n"
            f"Context:\n{context_blocks}\n\n"
            f"Question: {query}\n\n"
            f"Answer (cite source document and chunk for each claim):"
        )
        if llm_call is None:
            return "Retrieved context (no LLM configured):\n\n" + context_blocks
        return llm_call(prompt)

    # Rule #5: never merge chunks from different documents into one answer.
    # Group the passing chunks by source document.
    groups = {}
    for doc, meta, dist in passing:
        groups.setdefault(meta["doc_name"], []).append((doc, meta, dist))

    if len(groups) == 1:
        answer = _answer_group(query, next(iter(groups.values())), llm_call)
        return {"answer": answer, "cited_chunks": cited_chunks, "refused": False}

    # Multiple documents matched — answer each separately and label them so
    # claims from different policies are never blended into one statement.
    sections = []
    for doc_name, group in groups.items():
        ans = _answer_group(query, group, llm_call)
        sections.append(f"### From {doc_name}\n{ans}")
    answer = (
        "This query matches more than one policy document. Each is answered "
        "separately below; do not combine them into a single statement.\n\n"
        + "\n\n".join(sections)
    )
    return {"answer": answer, "cited_chunks": cited_chunks, "refused": False}

# ──────────────────────────────────────────────────────────────────────
# SKILL: naive_query  (run first to see failure modes)
# ──────────────────────────────────────────────────────────────────────
def naive_query(query: str, docs_dir: str = DOCS_DIR, llm_call=None) -> str:
    """
    Load all policy documents into context without retrieval.
    Run this BEFORE building your RAG pipeline to observe the failure modes.
    """
    text = ""
    for fname in sorted(os.listdir(docs_dir)):
        if not fname.endswith(".txt"):
            continue
        path = os.path.join(docs_dir, fname)
        with open(path, encoding="utf-8") as f:
            text += f.read() + "\n\n"

    if llm_call is not None:
        prompt = (
            f"Answer the question using the context below.\n\n"
            f"Context:\n{text}\n\n"
            f"Question: {query}\n\n"
            f"Answer:"
        )
        return llm_call(prompt)
    else:
        # Return the concatenated context if no LLM provided
        return (
            "No LLM configured — here is the full concatenated context:\n\n" + text
        )

# ──────────────────────────────────────────────────────────────────────
# PUBLIC ENTRYPOINT (called by UC-MCP via: from rag_server import query as rag_query)
# ──────────────────────────────────────────────────────────────────────
def query(question: str, llm_call=None) -> dict:
    """
    Public interface for UC-MCP to call.
    1. Ensures index is built (lazy).
    2. Calls retrieve_and_answer with the question.
    3. Returns {answer, cited_chunks, refused}
    """
    # Lazy index build — only when no index exists on disk.
    global _client, _collection
    if not os.path.exists(DB_PATH):
        build_index()

    collection = get_collection()
    embedder = get_embedder()

    result = retrieve_and_answer(question, collection, embedder, llm_call=llm_call)
    return result

# ──────────────────────────────────────────────────────────────────────
# OUTPUT HELPERS
# ──────────────────────────────────────────────────────────────────────
def _format_result(result: dict) -> str:
    """Render a retrieve_and_answer result as human-readable text."""
    lines = [f"Answer:\n{result['answer']}"]
    if result["cited_chunks"]:
        lines.append("Sources:")
        for c in result["cited_chunks"]:
            lines.append(f"  [{c['doc_name']}, chunk {c['chunk_index']}] score={c['score']}")
    if result.get("refused"):
        lines.append("[REFUSED — no chunks above threshold]")
    return "\n".join(lines)


def _write_out(path: str, payload, as_json: bool):
    """Write a result to a file: JSON when as_json, else the rendered text."""
    if as_json and isinstance(payload, (dict, list)):
        content = json.dumps(payload, indent=2, ensure_ascii=False)
    else:
        content = payload if isinstance(payload, str) else json.dumps(payload, indent=2, ensure_ascii=False)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    print(f"[rag_server] Output written to {path}")


# ──────────────────────────────────────────────────────────────────────
# MAIN
# ──────────────────────────────────────────────────────────────────────
def main():
    # Ensure stdout/stderr use UTF-8 so answers with non-ASCII chars (e.g. ₹, —)
    # do not crash on Windows consoles.
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    parser = argparse.ArgumentParser(description="UC-RAG RAG Server")
    parser.add_argument("--build-index", action="store_true",
                        help="Build ChromaDB index from policy documents")
    parser.add_argument("--query",       type=str,
                        help="Query the RAG server")
    parser.add_argument("--naive", action="store_true",
                        help="Run naive (no retrieval) mode to see failures")
    parser.add_argument("--json", action="store_true",
                        help="Emit the result as JSON instead of human-readable text")
    parser.add_argument("--out",  type=str,
                        help="Write the result (JSON or text) to this file path")
    parser.add_argument("--docs-dir", type=str,
                        default=DOCS_DIR,
                        help="Path to policy documents directory")
    parser.add_argument("--db-path", type=str,
                        default=DB_PATH,
                        help="Path to ChromaDB storage directory")
    args = parser.parse_args()

    if not args.build_index and not args.query and not args.naive:
        parser.print_help()
        sys.exit(1)

    if args.build_index:
        print("Building index...")
        build_index(args.docs_dir, args.db_path)
        print("Index built. Run with --query to test.")

    if args.query:
        # Import LLM adapter from uc-mcp
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../uc-mcp"))
        try:
            from llm_adapter import call_llm
            llm_call = call_llm
        except Exception:
            llm_call = None
            print("[rag_server] No LLM adapter found — queries will return retrieved context only.")

        if args.naive:
            result = naive_query(args.query, args.docs_dir, llm_call)
            if args.json:
                printed = json.dumps(result, indent=2, ensure_ascii=False)
            else:
                printed = f"Naive answer:\n{result}"
            print(printed)
            if args.out:
                _write_out(args.out, result, args.json)
            return

        result = query(args.query, llm_call=llm_call)
        if args.json:
            printed = json.dumps(result, indent=2, ensure_ascii=False)
        else:
            printed = _format_result(result)
        print(printed)
        if args.out:
            _write_out(args.out, result, args.json)

if __name__ == "__main__":
    main()
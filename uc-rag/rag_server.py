"""
UC-RAG — RAG Server
rag_server.py — Starter file

Build this using your AI coding tool:
1. Share the contents of agents.md, skills.md, and uc-rag/README.md
2. Ask the AI to implement this file following the enforcement rules
   in agents.md and the skill definitions in skills.md
3. Run with: python3 rag_server.py --build-index
4. Then:      python3 rag_server.py --query "your question here"

Stack:
  pip3 install sentence-transformers chromadb
  LLM: set your API key in llm_adapter.py (../uc-mcp/llm_adapter.py)
       or set environment variable GEMINI_API_KEY
"""

import argparse
import os
import re
import sys
from typing import Any, List, Optional

try:
    import chromadb
    from chromadb.config import Settings
except ImportError:  # pragma: no cover
    chromadb = None
    Settings = None

try:
    from sentence_transformers import SentenceTransformer
except ImportError:  # pragma: no cover
    SentenceTransformer = None

DOCS_DIR = os.path.join(os.path.dirname(__file__), "..", "data", "policy-documents")
DB_PATH = os.path.join(os.path.dirname(__file__), "chroma_db")
COLLECTION_NAME = "policy_docs"
MODEL_NAME = "all-MiniLM-L6-v2"
MAX_TOKENS = 400
TOP_K = 3
THRESHOLD = 0.3
REFUSAL_TEMPLATE = (
    "This question is not covered in the retrieved policy documents. "
    "Retrieved chunks: {sources}. Please contact the relevant department for guidance."
)

_embedder: Optional[Any] = None
_client: Optional[Any] = None
_collection: Optional[Any] = None


def _resolve_path(path: str) -> str:
    if os.path.isabs(path):
        return path
    return os.path.abspath(os.path.join(os.getcwd(), path))


def _split_sentences(text: str) -> List[str]:
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    return [s.strip() for s in sentences if s.strip()]


def _chunk_text(text: str, max_tokens: int = MAX_TOKENS) -> List[str]:
    sentences = _split_sentences(text)
    chunks: List[str] = []
    current_sentences: List[str] = []
    current_tokens = 0

    for sentence in sentences:
        sentence_tokens = len(sentence.split())
        if current_sentences and current_tokens + sentence_tokens > max_tokens:
            chunks.append(" ".join(current_sentences))
            current_sentences = [sentence]
            current_tokens = sentence_tokens
        else:
            current_sentences.append(sentence)
            current_tokens += sentence_tokens

    if current_sentences:
        chunks.append(" ".join(current_sentences))

    return chunks


def chunk_documents(docs_dir: str, max_tokens: int = MAX_TOKENS) -> list[dict]:
    """
    Load all .txt files from docs_dir.
    Split each into chunks of max_tokens, respecting sentence boundaries.
    Return list of: {doc_name, chunk_index, text}
    """
    docs_dir = _resolve_path(docs_dir)
    results: List[dict] = []

    if not os.path.isdir(docs_dir):
        raise FileNotFoundError(f"Policy documents directory not found: {docs_dir}")

    for fname in sorted(os.listdir(docs_dir)):
        if not fname.endswith(".txt"):
            continue

        path = os.path.join(docs_dir, fname)
        with open(path, "r", encoding="utf-8") as handle:
            text = handle.read()

        chunks = _chunk_text(text, max_tokens=max_tokens)
        for chunk_index, chunk_text in enumerate(chunks):
            results.append({
                "doc_name": fname,
                "chunk_index": chunk_index,
                "text": chunk_text,
            })

    return results


def get_embedder():
    global _embedder
    if _embedder is None:
        if SentenceTransformer is None:
            raise ImportError("sentence-transformers is not installed. Install it with pip install sentence-transformers")
        _embedder = SentenceTransformer(MODEL_NAME)
    return _embedder


def get_collection(db_path: str):
    global _client, _collection
    if _collection is None:
        if chromadb is None:
            raise ImportError("chromadb is not installed. Install it with pip install chromadb")
        _client = chromadb.PersistentClient(path=db_path)
        try:
            _collection = _client.get_collection(COLLECTION_NAME)
        except Exception:
            _collection = None
    return _collection


def build_index(docs_dir: str, db_path: str = DB_PATH):
    """
    Chunk all documents and store embeddings in ChromaDB.
    Called once before querying.
    """
    docs_dir = _resolve_path(docs_dir)
    db_path = _resolve_path(db_path)

    chunks = chunk_documents(docs_dir)
    embedder = get_embedder()

    if chromadb is None:
        raise ImportError("chromadb is not installed. Install it with pip install chromadb")

    client = chromadb.PersistentClient(path=db_path)
    try:
        client.delete_collection(COLLECTION_NAME)
    except Exception:
        pass
    collection = client.create_collection(COLLECTION_NAME)

    texts = [chunk["text"] for chunk in chunks]
    ids = [f"{chunk['doc_name']}::chunk_{chunk['chunk_index']}" for chunk in chunks]
    metadatas = [{"doc_name": chunk["doc_name"], "chunk_index": chunk["chunk_index"]} for chunk in chunks]
    embeddings = embedder.encode(texts, show_progress_bar=False).tolist()

    collection.add(ids=ids, documents=texts, metadatas=metadatas, embeddings=embeddings)

    global _client, _collection
    _client = client
    _collection = collection

    return collection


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
    """
    if not query or not query.strip():
        return {"answer": "Please provide a question to search the policy documents.", "cited_chunks": []}

    query_embedding = embedder.encode([query]).tolist()
    results = collection.query(
        query_embeddings=query_embedding,
        n_results=top_k,
        include=["documents", "metadatas", "distances"],
    )

    docs = results["documents"][0]
    metadatas = results["metadatas"][0]
    distances = results["distances"][0]

    distance_threshold = (1.0 - threshold) * 2.0
    passing = []

    for doc, meta, dist in zip(docs, metadatas, distances):
        if dist <= distance_threshold:
            similarity = round(max(0.0, 1.0 - (dist / 2.0)), 3)
            passing.append((doc, meta, dist, similarity))

    if not passing:
        sources = ", ".join(
            f"{meta['doc_name']}::chunk_{meta['chunk_index']}"
            for _, meta, _ in zip(docs, metadatas, distances)
        ) or "none"
        return {
            "answer": REFUSAL_TEMPLATE.format(sources=sources),
            "cited_chunks": [],
            "refused": True,
        }

    context_blocks = []
    cited_chunks = []
    for doc, meta, dist, similarity in passing:
        context_blocks.append(f"[Source: {meta['doc_name']}, chunk {meta['chunk_index']}]\n{doc}")
        cited_chunks.append({
            "doc_name": meta["doc_name"],
            "chunk_index": meta["chunk_index"],
            "score": similarity,
        })

    prompt = (
        "Answer the question using ONLY the retrieved policy context below. "
        "Do not add information from outside the provided context. "
        "If the answer is not supported by the context, say so explicitly.\n\n"
        f"Context:\n{'\n\n'.join(context_blocks)}\n\n"
        f"Question: {query}\n\n"
        "Answer and cite the source document and chunk for each claim."
    )

    answer = llm_call(prompt) if llm_call else (
        "Retrieved context (no LLM configured):\n\n" + "\n\n---\n\n".join(context_blocks)
    )

    return {"answer": answer, "cited_chunks": cited_chunks, "refused": False}


def naive_query(query: str, docs_dir: str, llm_call):
    """
    Load all documents into context without retrieval.
    Run this BEFORE building your RAG pipeline to observe the failure modes.
    """
    docs_dir = _resolve_path(docs_dir)
    texts = []
    for fname in sorted(os.listdir(docs_dir)):
        if not fname.endswith(".txt"):
            continue
        path = os.path.join(docs_dir, fname)
        with open(path, "r", encoding="utf-8") as handle:
            texts.append(f"[{fname}]\n{handle.read()}")

    combined_context = "\n\n".join(texts)
    prompt = (
        "Answer the question using the following policy documents, but do not enforce retrieval boundaries.\n\n"
        f"Context:\n{combined_context}\n\n"
        f"Question: {query}"
    )
    return llm_call(prompt) if llm_call else combined_context


def query(question: str, llm_call=None) -> dict:
    """
    Public interface for UC-MCP and other callers.
    Returns: {answer, cited_chunks, refused}
    """
    docs_dir = _resolve_path(DOCS_DIR)
    db_path = _resolve_path(DB_PATH)

    collection = get_collection(db_path)
    if collection is None:
        collection = build_index(docs_dir, db_path)

    embedder = get_embedder()
    return retrieve_and_answer(question, collection, embedder, llm_call)


def main():
    parser = argparse.ArgumentParser(description="UC-RAG RAG Server")
    parser.add_argument("--build-index", action="store_true",
                        help="Build ChromaDB index from policy documents")
    parser.add_argument("--query", type=str,
                        help="Query the RAG server")
    parser.add_argument("--naive", action="store_true",
                        help="Run naive (no retrieval) mode to see failures")
    parser.add_argument("--docs-dir", type=str,
                        default=os.path.join("..", "data", "policy-documents"),
                        help="Path to policy documents directory")
    parser.add_argument("--db-path", type=str,
                        default=os.path.join(".", "chroma_db"),
                        help="Path to ChromaDB storage directory")
    args = parser.parse_args()

    docs_dir = _resolve_path(args.docs_dir)
    db_path = _resolve_path(args.db_path)

    if not args.build_index and not args.query:
        parser.print_help()
        sys.exit(1)

    if args.build_index:
        print("Building index...")
        build_index(docs_dir, db_path)
        print("Index built. Run with --query to test.")

    if args.query:
        try:
            sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "uc-mcp"))
            from llm_adapter import call_llm
        except Exception:
            call_llm = None

        if args.naive:
            result = naive_query(args.query, docs_dir, call_llm)
            print(f"\nNaive answer:\n{result}")
        else:
            collection = get_collection(db_path)
            if collection is None:
                print("Index not found. Building index first...")
                collection = build_index(docs_dir, db_path)

            embedder = get_embedder()
            result = retrieve_and_answer(args.query, collection, embedder, call_llm)
            print(f"\nAnswer:\n{result['answer']}")
            if result.get("cited_chunks"):
                print("\nCited chunks:")
                for chunk in result["cited_chunks"]:
                    print(f"  - {chunk['doc_name']} :: chunk {chunk['chunk_index']} (score {chunk['score']})")
            if result.get("refused"):
                print("\nRefused due to low similarity or no retrieved context.")


if __name__ == "__main__":
    main()

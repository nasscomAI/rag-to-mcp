"""
UC-RAG — RAG Server
rag_server.py — RAG implementation
Stack: sentence-transformers · ChromaDB · LLM (swappable)
"""

import argparse
import json
import os
import re
import sys

import chromadb
from sentence_transformers import SentenceTransformer

DOCS_DIR = os.path.join(os.path.dirname(__file__), "../data/policy-documents")
DB_PATH = os.path.join(os.path.dirname(__file__), "./chroma_db")
COLLECTION_NAME = "policy_docs"
MODEL_NAME = "all-MiniLM-L6-v2"
MAX_TOKENS = 400
TOP_K = 3
THRESHOLD = 0.3

REFUSAL_TEMPLATE = (
    "This question is not covered in the retrieved policy documents. "
    "Retrieved chunks: {sources}. "
    "Please contact the relevant department for guidance."
)


def _split_sentences(text: str) -> list[str]:
    sentences = re.split(r'(?<=[.!?])\s+', text.strip())
    return [s.strip() for s in sentences if s.strip()]


def chunk_documents(docs_dir: str, max_tokens: int = MAX_TOKENS) -> list[dict]:
    results = []
    if not os.path.isdir(docs_dir):
        print(f"[rag_server] WARNING: docs_dir not found: {docs_dir}", file=sys.stderr)
        return results
    for fname in sorted(os.listdir(docs_dir)):
        if not fname.endswith(".txt"):
            continue
        fpath = os.path.join(docs_dir, fname)
        try:
            text = open(fpath, encoding="utf-8").read()
        except (OSError, UnicodeDecodeError) as e:
            print(f"[rag_server] WARNING: skipping {fname}: {e}", file=sys.stderr)
            continue
        sentences = _split_sentences(text)
        chunks = []
        current = []
        count = 0
        for sentence in sentences:
            words = len(sentence.split())
            if count + words > max_tokens and current:
                chunks.append(" ".join(current))
                current = [sentence]
                count = words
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


def build_index(docs_dir: str = DOCS_DIR, db_path: str = DB_PATH):
    print("[rag_server] Loading embedder...")
    embedder = SentenceTransformer(MODEL_NAME)
    print("[rag_server] Chunking documents...")
    chunks = chunk_documents(docs_dir)
    if not chunks:
        print("[rag_server] ERROR: no chunks created. Check docs_dir.", file=sys.stderr)
        sys.exit(1)
    print(f"[rag_server] Indexing {len(chunks)} chunks from {len(set(c['doc_name'] for c in chunks))} documents...")
    client = chromadb.PersistentClient(path=db_path)
    try:
        client.delete_collection(COLLECTION_NAME)
    except Exception:
        pass
    collection = client.create_collection(COLLECTION_NAME)
    ids = [c["id"] for c in chunks]
    texts = [c["text"] for c in chunks]
    metadatas = [{"doc_name": c["doc_name"], "chunk_index": c["chunk_index"]} for c in chunks]
    print("[rag_server] Computing embeddings...")
    embeddings = embedder.encode(texts, show_progress_bar=True).tolist()
    collection.add(ids=ids, documents=texts, metadatas=metadatas, embeddings=embeddings)
    print(f"[rag_server] Index built at {db_path}")


def retrieve_and_answer(
    query: str,
    collection,
    embedder,
    llm_call,
    top_k: int = TOP_K,
    threshold: float = THRESHOLD,
) -> dict:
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
    passing = [
        (doc, meta, dist)
        for doc, meta, dist in zip(docs, metadatas, distances)
        if dist <= distance_threshold
    ]
    cited_chunks = [
        {
            "doc_name": m["doc_name"],
            "chunk_index": m["chunk_index"],
            "score": round(1.0 - d / 2.0, 3),
            "text": (doc[:200] + "...") if len(doc) > 200 else doc,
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
    context_blocks = "\n\n".join(
        f"[Source: {m['doc_name']}, chunk {m['chunk_index']}]\n{doc}"
        for doc, m, _ in passing
    )
    prompt = (
        f"Answer the following question using ONLY the provided context.\n"
        f"Do not use any information outside the context.\n"
        f"If the answer is not in the context, say so explicitly.\n\n"
        f"Context:\n{context_blocks}\n\n"
        f"Question: {query}\n\n"
        f"Answer (cite source document and chunk for each claim):"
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
    return {
        "answer": answer,
        "cited_chunks": cited_chunks,
        "refused": False,
    }


def naive_query(query: str, docs_dir: str, llm_call):
    if not os.path.isdir(docs_dir):
        return f"[ERROR] docs_dir not found: {docs_dir}"
    all_text = []
    for fname in sorted(os.listdir(docs_dir)):
        if not fname.endswith(".txt"):
            continue
        fpath = os.path.join(docs_dir, fname)
        try:
            all_text.append(f"=== {fname} ===\n" + open(fpath, encoding="utf-8").read())
        except OSError as e:
            print(f"[rag_server] WARNING: skipping {fname}: {e}", file=sys.stderr)
    combined = "\n\n".join(all_text)
    prompt = (
        f"Answer the following question based on the provided documents.\n\n"
        f"Documents:\n{combined}\n\n"
        f"Question: {query}\n\n"
        f"Answer:"
    )
    if llm_call is None:
        return f"[NAIVE MODE] No LLM configured.\n\nDocuments loaded:\n{combined[:1000]}..."
    return llm_call(prompt)


def query(question: str, llm_call=None) -> dict:
    embedder = SentenceTransformer(MODEL_NAME)
    client = chromadb.PersistentClient(path=DB_PATH)
    try:
        collection = client.get_collection(COLLECTION_NAME)
    except Exception:
        raise RuntimeError(
            "Index not built. Run: python3 rag_server.py --build-index"
        )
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
                        default=DOCS_DIR,
                        help="Path to policy documents directory")
    parser.add_argument("--db-path", type=str,
                        default=DB_PATH,
                        help="Path to ChromaDB storage directory")
    parser.add_argument("--json", action="store_true",
                        help="Output as JSON")
    args = parser.parse_args()

    if not args.build_index and not args.query:
        parser.print_help()
        sys.exit(1)

    if args.build_index:
        build_index(args.docs_dir, args.db_path)
        print("Index built. Run with --query to test.")

    if args.query:
        if args.naive:
            sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../uc-mcp"))
            try:
                from llm_adapter import call_llm
                llm_call = call_llm
            except Exception:
                print("[rag_server] No LLM adapter found — running naive without LLM.")
                llm_call = None
            result = naive_query(args.query, args.docs_dir, llm_call)
            print(f"\nNaive answer:\n{result}")
        else:
            embedder = SentenceTransformer(MODEL_NAME)
            client = chromadb.PersistentClient(path=args.db_path)
            try:
                collection = client.get_collection(COLLECTION_NAME)
            except Exception:
                print("[rag_server] ERROR: Index not found.", file=sys.stderr)
                print("Run first: python3 rag_server.py --build-index", file=sys.stderr)
                sys.exit(1)
            sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../uc-mcp"))
            try:
                from llm_adapter import call_llm
                llm_call = call_llm
            except Exception:
                print("[rag_server] No LLM adapter found — returning retrieved chunks only.")
                llm_call = None
            result = retrieve_and_answer(
                args.query, collection, embedder, llm_call
            )
            if args.json:
                print(json.dumps(result, indent=2))
            else:
                print(f"\nAnswer:\n{result['answer']}")
                if result["cited_chunks"]:
                    print(f"\nSources:")
                    for c in result["cited_chunks"]:
                        print(f"  [{c['doc_name']}, chunk {c['chunk_index']}] score={c['score']}")
                if result.get("refused"):
                    print("\n[REFUSED — no chunks above threshold]")


if __name__ == "__main__":
    main()

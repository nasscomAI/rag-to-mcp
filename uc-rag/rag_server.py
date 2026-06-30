"""
UC-RAG — RAG Server
sentence-transformers + ChromaDB + Gemini
"""
import argparse
import os
import re
import sys

import chromadb
from chromadb.config import Settings
from sentence_transformers import SentenceTransformer


DOCS_DIR = os.path.join(os.path.dirname(__file__), "../data/policy-documents")
DB_PATH = os.path.join(os.path.dirname(__file__), "./chroma_db")
COLLECTION = "policy_docs"
MODEL_NAME = "all-MiniLM-L6-v2"
MAX_TOKENS  = 400
TOP_K       = 3
THRESHOLD   = 0.30

REFUSAL_TEMPLATE = (
    "This question is not covered in the retrieved policy documents. "
    "Retrieved chunks: {sources}. "
    "Please contact the relevant department for guidance."
)


_embedder = None
def get_embedder():
    global _embedder
    if _embedder is None:
        _embedder = SentenceTransformer(MODEL_NAME)
    return _embedder


_client = None
_collection = None
def get_collection():
    global _client, _collection
    if _collection is None:
        _client = chromadb.PersistentClient(path=DB_PATH)
        try:
            _collection = _client.get_collection(COLLECTION)
        except Exception:
            _collection = None
    return _collection


def _split_sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]


def _chunk_text(text: str, max_tokens: int = MAX_TOKENS) -> list[str]:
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


def chunk_documents(docs_dir: str = DOCS_DIR) -> list[dict]:
    results = []
    if not os.path.isdir(docs_dir):
        print(f"Warning: Directory not found: {docs_dir}", file=sys.stderr)
        return results
    for fname in sorted(os.listdir(docs_dir)):
        if not fname.endswith(".txt"):
            continue
        path = os.path.join(docs_dir, fname)
        try:
            text = open(path, encoding="utf-8").read()
        except Exception as e:
            print(f"Warning: Could not read {fname}: {e}", file=sys.stderr)
            continue
        chunks = _chunk_text(text)
        for i, chunk in enumerate(chunks):
            results.append({
                "doc_name": fname,
                "chunk_index": i,
                "text": chunk,
                "id": f"{fname}::chunk_{i}",
            })
    return results


def build_index(docs_dir: str = DOCS_DIR, db_path: str = DB_PATH):
    global _client, _collection
    embedder = get_embedder()
    chunks = chunk_documents(docs_dir)

    if not chunks:
        print("No documents found to index.", file=sys.stderr)
        return

    _client = chromadb.PersistentClient(path=db_path)
    try:
        _client.delete_collection(COLLECTION)
    except Exception:
        pass
    _collection = _client.create_collection(COLLECTION)

    doc_count = len(set(c["doc_name"] for c in chunks))
    print(f"Indexing {len(chunks)} chunks from {doc_count} documents...")
    ids = [c["id"] for c in chunks]
    texts = [c["text"] for c in chunks]
    metadatas = [{"doc_name": c["doc_name"], "chunk_index": c["chunk_index"]} for c in chunks]
    embeddings = embedder.encode(texts, show_progress_bar=True).tolist()

    _collection.add(ids=ids, documents=texts, metadatas=metadatas, embeddings=embeddings)
    print(f"Index built at {db_path}")


def retrieve_and_answer(
    query: str,
    llm_call=None,
    top_k: int = TOP_K,
    threshold: float = THRESHOLD,
) -> dict:
    collection = get_collection()
    if collection is None:
        raise RuntimeError(
            "Index not built. Run: python3 rag_server.py --build-index"
        )

    embedder = get_embedder()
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
            "text": doc[:200] + "..." if len(doc) > 200 else doc,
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
        f"Answer the following question using ONLY the provided context. "
        f"Do not use any information outside the context. "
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


def query(question: str, llm_call=None) -> dict:
    return retrieve_and_answer(question, llm_call=llm_call)


def naive_query(query: str, docs_dir: str, llm_call):
    texts = []
    if not os.path.isdir(docs_dir):
        return f"[ERROR] Directory not found: {docs_dir}"
    for fname in sorted(os.listdir(docs_dir)):
        if not fname.endswith(".txt"):
            continue
        path = os.path.join(docs_dir, fname)
        try:
            texts.append(f"=== {fname} ===\n" + open(path, encoding="utf-8").read())
        except Exception as e:
            print(f"Warning: Could not read {fname}: {e}", file=sys.stderr)

    full_context = "\n\n".join(texts)
    prompt = (
        f"Answer the following question using the policy documents below. "
        f"Cite the document name for each claim.\n\n"
        f"Documents:\n{full_context}\n\n"
        f"Question: {query}\n\n"
        f"Answer:"
    )
    if llm_call is None:
        return prompt
    return llm_call(prompt)


def main():
    parser = argparse.ArgumentParser(description="UC-RAG RAG Server")
    parser.add_argument("--build-index", action="store_true")
    parser.add_argument("--query", type=str)
    parser.add_argument("--naive", action="store_true")
    parser.add_argument("--docs-dir", type=str, default=DOCS_DIR)
    parser.add_argument("--db-path", type=str, default=DB_PATH)
    args = parser.parse_args()

    if not args.build_index and not args.query:
        parser.print_help()
        sys.exit(1)

    if args.build_index:
        print("Building index...")
        build_index(args.docs_dir, args.db_path)
        print("Index built. Run with --query to test.")

    if args.query:
        llm_call = None
        try:
            sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../uc-mcp"))
            from llm_adapter import call_llm
            llm_call = call_llm
        except Exception:
            print("No LLM adapter found — returning retrieved chunks only.", file=sys.stderr)

        if args.naive:
            result = naive_query(args.query, args.docs_dir, llm_call)
            print(f"\nNaive answer:\n{result}")
        else:
            result = retrieve_and_answer(args.query, llm_call=llm_call)
            print(f"\nAnswer:\n{result['answer']}")
            if result["cited_chunks"]:
                print("\nSources:")
                for c in result["cited_chunks"]:
                    print(f"  [{c['doc_name']}, chunk {c['chunk_index']}] score={c['score']}")
            if result.get("refused"):
                print("\n[REFUSED — no chunks above threshold]")


if __name__ == "__main__":
    main()

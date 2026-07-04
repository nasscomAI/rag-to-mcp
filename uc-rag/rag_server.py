"""
UC-RAG — RAG Server
rag_server.py — Completed implementation
"""
import argparse
import os
import sys

import chromadb
from chromadb.config import Settings
from sentence_transformers import SentenceTransformer

MODEL_NAME = "all-MiniLM-L6-v2"
COLLECTION_NAME = "policy_docs"
MAX_TOKENS = 400
TOP_K = 3
THRESHOLD = 0.6
REFUSAL_TEMPLATE = (
    "This question is not covered in the retrieved policy documents. "
    "Retrieved chunks: {sources}. Please contact the relevant department for guidance."
)


def _split_sentences(text: str) -> list[str]:
    import re

    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    return [sentence.strip() for sentence in sentences if sentence.strip()]


def get_embedder():
    return SentenceTransformer(MODEL_NAME)


def get_collection(db_path: str):
    client = chromadb.PersistentClient(path=db_path)
    try:
        return client.get_collection(COLLECTION_NAME)
    except Exception:
        return None


# --- SKILL: chunk_documents ---
def chunk_documents(docs_dir: str, max_tokens: int = MAX_TOKENS) -> list[dict]:
    """
    Load all .txt files from docs_dir.
    Split each into chunks of max_tokens, respecting sentence boundaries.
    Return list of: {doc_name, chunk_index, text}
    """
    chunks = []
    for filename in sorted(os.listdir(docs_dir)):
        if not filename.endswith(".txt"):
            continue
        path = os.path.join(docs_dir, filename)
        with open(path, encoding="utf-8") as file:
            text = file.read()

        sentences = _split_sentences(text)
        current_chunk = []
        current_count = 0
        chunk_index = 0

        for sentence in sentences:
            token_count = len(sentence.split())
            if current_count + token_count > max_tokens and current_chunk:
                chunks.append({
                    "doc_name": filename,
                    "chunk_index": chunk_index,
                    "text": " ".join(current_chunk),
                })
                chunk_index += 1
                current_chunk = [sentence]
                current_count = token_count
            else:
                current_chunk.append(sentence)
                current_count += token_count

        if current_chunk:
            chunks.append({
                "doc_name": filename,
                "chunk_index": chunk_index,
                "text": " ".join(current_chunk),
            })

    return chunks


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
    Return: {answer, cited_chunks: [{doc_name, chunk_index, score}]}
    """
    if collection is None:
        raise RuntimeError("ChromaDB collection is not available. Build the index first.")

    query_embedding = embedder.encode([query]).tolist()
    results = collection.query(
        query_embeddings=query_embedding,
        n_results=top_k,
        include=["documents", "metadatas", "distances"],
    )

    documents = results["documents"][0]
    metadatas = results["metadatas"][0]
    distances = results["distances"][0]

    retrieved = []
    for doc, metadata, distance in zip(documents, metadatas, distances):
        score = 1.0 - (distance / 2.0)
        if score >= threshold:
            retrieved.append((doc, metadata, score))

    if not retrieved:
        sources = ", ".join(
            f"{metadata['doc_name']}::chunk_{metadata['chunk_index']}"
            for metadata in metadatas
        ) or "none"
        return {
            "answer": REFUSAL_TEMPLATE.format(sources=sources),
            "cited_chunks": [],
            "refused": True,
        }

    cited_chunks = [
        {
            "doc_name": metadata["doc_name"],
            "chunk_index": metadata["chunk_index"],
            "score": round(score, 3),
        }
        for _, metadata, score in retrieved
    ]

    context_blocks = []
    for doc_text, metadata, score in retrieved:
        context_blocks.append(
            f"[Source: {metadata['doc_name']}, chunk {metadata['chunk_index']}]\n{doc_text}"
        )
    context = "\n\n".join(context_blocks)

    prompt = (
        "Answer the following question using ONLY the provided context. "
        "Do not use information from outside these documents. "
        "If the answer cannot be found in the context, say so explicitly. "
        "Cite each source document name and chunk index for every claim.\n\n"
        f"Context:\n{context}\n\n"
        f"Question: {query}\n\n"
        "Answer:"
    )

    if llm_call is None:
        answer = (
            "Retrieved context (LLM not configured):\n\n"
            + "\n\n---\n\n".join(context_blocks)
        )
    else:
        answer = llm_call(prompt)

    return {
        "answer": answer,
        "cited_chunks": cited_chunks,
        "refused": False,
    }


# --- INDEX BUILDER ---
def build_index(docs_dir: str, db_path: str = "./chroma_db"):
    """
    Chunk all documents and store embeddings in ChromaDB.
    Called once before querying.
    """
    chunks = chunk_documents(docs_dir, MAX_TOKENS)
    if not chunks:
        raise RuntimeError(f"No .txt documents found in {docs_dir}")

    embedder = get_embedder()
    client = chromadb.PersistentClient(path=db_path)
    try:
        client.delete_collection(COLLECTION_NAME)
    except Exception:
        pass
    collection = client.create_collection(name=COLLECTION_NAME)

    ids = [f"{chunk['doc_name']}::chunk_{chunk['chunk_index']}" for chunk in chunks]
    texts = [chunk["text"] for chunk in chunks]
    metadatas = [
        {"doc_name": chunk["doc_name"], "chunk_index": chunk["chunk_index"]}
        for chunk in chunks
    ]
    embeddings = embedder.encode(texts, show_progress_bar=True).tolist()

    collection.add(
        ids=ids,
        documents=texts,
        metadatas=metadatas,
        embeddings=embeddings,
    )


# --- NAIVE MODE (run this first to see failure modes) ---
def naive_query(query: str, docs_dir: str, llm_call):
    """
    Load all documents into context without retrieval.
    Run this BEFORE building your RAG pipeline to observe the failure modes.
    """
    texts = []
    for filename in sorted(os.listdir(docs_dir)):
        if not filename.endswith(".txt"):
            continue
        path = os.path.join(docs_dir, filename)
        with open(path, encoding="utf-8") as file:
            texts.append(file.read())

    context = "\n\n".join(texts)
    prompt = (
        "Answer the following question using the provided policy documents. "
        "Do not invent information or use anything outside the documents.\n\n"
        f"Documents:\n{context}\n\n"
        f"Question: {query}\n\n"
        "Answer:"
    )

    if llm_call is None:
        return (
            "Naive mode result (LLM not configured):\n\n"
            f"{prompt[:2000]}..."
        )
    return llm_call(prompt)


def query(question: str, llm_call=None) -> dict:
    """
    Public interface for UC-MCP to call.
    Returns {answer, cited_chunks, refused}
    """
    collection = get_collection("./chroma_db")
    return retrieve_and_answer(question, collection, get_embedder(), llm_call)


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
        if args.naive:
            sys.path.insert(0, "../uc-mcp")
            from llm_adapter import call_llm
            result = naive_query(args.query, args.docs_dir, call_llm)
            print(f"\nNaive answer:\n{result}")
        else:
            sys.path.insert(0, "../uc-mcp")
            try:
                from llm_adapter import call_llm
            except Exception as exc:
                print("[rag_server] Warning: LLM adapter not configured or failed to import.")
                print(str(exc))
                call_llm = None

            collection = get_collection(args.db_path)
            if collection is None:
                raise RuntimeError(
                    "Index not found. Run: python3 rag_server.py --build-index"
                )
            result = retrieve_and_answer(
                args.query,
                collection,
                get_embedder(),
                call_llm,
                top_k=TOP_K,
                threshold=THRESHOLD,
            )
            print(f"\nAnswer:\n{result['answer']}")


if __name__ == "__main__":
    main()

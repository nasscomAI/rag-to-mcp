"""
UC-RAG — RAG Server

Indexes CMC policy documents, retrieves grounded context, and produces
cited answers without combining source documents in a single response.
"""
import argparse
import json
import os
import re
import sys

DOCS_DIR = os.path.join(os.path.dirname(__file__), "..", "data", "policy-documents")
DB_PATH = os.path.join(os.path.dirname(__file__), "chroma_db")
COLLECTION_NAME = "policy_documents"
MODEL_NAME = "all-MiniLM-L6-v2"
REFUSAL_TEMPLATE = (
    "This question is not covered in the retrieved policy documents. "
    "Retrieved chunks: {sources}. Please contact the relevant department for guidance."
)


def _split_sentences(text: str) -> list[str]:
    return [sentence.strip() for sentence in re.split(r"(?<=[.!?])\s+", text.strip()) if sentence.strip()]


def _token_count(text: str) -> int:
    return len(re.findall(r"\S+", text))


# --- SKILL: chunk_documents ---
def chunk_documents(docs_dir: str, max_tokens: int = 400) -> list[dict]:
    """Load policy documents and split them into sentence-boundary chunks."""
    if max_tokens <= 0:
        raise ValueError("max_tokens must be greater than zero")
    if not os.path.isdir(docs_dir):
        raise FileNotFoundError(f"Policy document directory not found: {docs_dir}")

    chunks = []
    for doc_name in sorted(name for name in os.listdir(docs_dir) if name.endswith(".txt")):
        with open(os.path.join(docs_dir, doc_name), encoding="utf-8") as document:
            sentences = _split_sentences(document.read())
        current, current_tokens, chunk_index = [], 0, 0
        for sentence in sentences:
            sentence_tokens = _token_count(sentence)
            if sentence_tokens > max_tokens:
                raise ValueError(f"{doc_name} contains a sentence longer than {max_tokens} tokens")
            if current and current_tokens + sentence_tokens > max_tokens:
                chunks.append({"doc_name": doc_name, "chunk_index": chunk_index, "text": " ".join(current)})
                chunk_index += 1
                current, current_tokens = [], 0
            current.append(sentence)
            current_tokens += sentence_tokens
        if current:
            chunks.append({"doc_name": doc_name, "chunk_index": chunk_index, "text": " ".join(current)})
    if not chunks:
        raise ValueError(f"No readable .txt policy documents found in {docs_dir}")
    return chunks


_embedder = None


def _get_embedder():
    global _embedder
    if _embedder is None:
        from sentence_transformers import SentenceTransformer
        _embedder = SentenceTransformer(MODEL_NAME)
    return _embedder


def _get_collection(db_path: str):
    import chromadb
    client = chromadb.PersistentClient(path=db_path)
    return client.get_collection(COLLECTION_NAME)


def _cited_chunks(documents: list, metadatas: list, distances: list, threshold: float) -> list[dict]:
    cited = []
    for document, metadata, distance in zip(documents, metadatas, distances):
        score = 1.0 - float(distance) / 2.0
        if score >= threshold:
            cited.append({
                "doc_name": metadata["doc_name"],
                "chunk_index": metadata["chunk_index"],
                "score": round(score, 3),
                "text": document,
            })
    return cited


def _answer_from_source(query: str, source: dict, llm_call) -> str:
    citation = f"[{source['doc_name']}, chunk {source['chunk_index']}]"
    if llm_call is None:
        return f"{source['text']}\n\nSource: {citation}"
    prompt = (
        "Answer the question using ONLY the policy context below. Do not infer, add facts, "
        "or combine it with another document. If the context does not answer the question, "
        "say that it does not answer it. Include the supplied source citation exactly once.\n\n"
        f"Policy context:\n{source['text']}\n\nQuestion: {query}\n"
        f"Required citation: {citation}"
    )
    answer = llm_call(prompt).strip()
    if not answer or answer.startswith("[LLM ERROR]") or answer.startswith("[LLM NOT CONFIGURED]"):
        return f"{source['text']}\n\nSource: {citation}"
    return answer if citation in answer else f"{answer}\n\nSource: {citation}"


# --- SKILL: retrieve_and_answer ---
def retrieve_and_answer(
    query: str,
    collection,
    embedder,
    llm_call,
    top_k: int = 3,
    threshold: float = 0.6,
) -> dict:
    """Retrieve threshold-qualified chunks and answer from one document only."""
    if not isinstance(query, str) or not query.strip():
        raise ValueError("query must be a non-empty string")
    if not 0 <= threshold <= 1:
        raise ValueError("threshold must be between 0 and 1")

    result = collection.query(
        query_embeddings=embedder.encode([query]).tolist(),
        n_results=top_k,
        include=["documents", "metadatas", "distances"],
    )
    documents = result.get("documents", [[]])[0]
    metadatas = result.get("metadatas", [[]])[0]
    distances = result.get("distances", [[]])[0]
    cited_chunks = _cited_chunks(documents, metadatas, distances, threshold)
    retrieved_sources = ", ".join(
        f"{metadata['doc_name']}::chunk_{metadata['chunk_index']}"
        for metadata in metadatas
    ) or "none"

    if not cited_chunks:
        return {
            "answer": REFUSAL_TEMPLATE.format(sources=retrieved_sources),
            "cited_chunks": [],
            "refused": True,
        }

    # Keep answers grounded in exactly one source document. Other relevant
    # document chunks remain cited for callers but are never merged into text.
    selected = max(cited_chunks, key=lambda chunk: chunk["score"])
    answer = _answer_from_source(query, selected, llm_call)
    return {"answer": answer, "cited_chunks": cited_chunks, "refused": False}


# --- INDEX BUILDER ---
def build_index(docs_dir: str = DOCS_DIR, db_path: str = DB_PATH):
    """Chunk policy documents, embed them, and replace the persistent Chroma collection."""
    import chromadb

    chunks = chunk_documents(docs_dir, max_tokens=120)
    embedder = _get_embedder()
    client = chromadb.PersistentClient(path=db_path)
    try:
        client.delete_collection(COLLECTION_NAME)
    except Exception:
        pass
    collection = client.create_collection(COLLECTION_NAME, metadata={"hnsw:space": "cosine"})
    collection.add(
        ids=[f"{chunk['doc_name']}::chunk_{chunk['chunk_index']}" for chunk in chunks],
        documents=[chunk["text"] for chunk in chunks],
        metadatas=[{"doc_name": chunk["doc_name"], "chunk_index": chunk["chunk_index"]} for chunk in chunks],
        embeddings=embedder.encode([chunk["text"] for chunk in chunks], show_progress_bar=True).tolist(),
    )
    return {"chunks": len(chunks), "documents": len({chunk["doc_name"] for chunk in chunks}), "collection": collection}


def query(question: str, llm_call=None, db_path: str = DB_PATH) -> dict:
    """Public interface used by the MCP server."""
    collection = _get_collection(db_path)
    return retrieve_and_answer(question, collection, _get_embedder(), llm_call)


# --- NAIVE MODE (run this first to see failure modes) ---
def naive_query(query_text: str, docs_dir: str, llm_call):
    """Load all documents and query without retrieval safeguards for comparison only."""
    documents = []
    for doc_name in sorted(name for name in os.listdir(docs_dir) if name.endswith(".txt")):
        with open(os.path.join(docs_dir, doc_name), encoding="utf-8") as document:
            documents.append(f"[{doc_name}]\n{document.read()}")
    return llm_call(f"Answer this policy question:\n{query_text}\n\nDocuments:\n" + "\n\n".join(documents))


def main():
    parser = argparse.ArgumentParser(description="UC-RAG RAG Server")
    parser.add_argument("--build-index", action="store_true", help="Build ChromaDB index from policy documents")
    parser.add_argument("--query", type=str, help="Query the RAG server")
    parser.add_argument("--naive", action="store_true", help="Run naive mode without retrieval")
    parser.add_argument("--docs-dir", type=str, default=DOCS_DIR, help="Path to policy documents directory")
    parser.add_argument("--db-path", type=str, default=DB_PATH, help="Path to ChromaDB storage directory")
    parser.add_argument("--json", action="store_true", help="Output query result as JSON")
    args = parser.parse_args()
    if not args.build_index and not args.query:
        parser.print_help()
        return
    if args.build_index:
        summary = build_index(args.docs_dir, args.db_path)
        print(f"Indexed {summary['chunks']} chunks from {summary['documents']} documents.")
    if args.query:
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "uc-mcp"))
        from llm_adapter import call_llm
        if args.naive:
            print(naive_query(args.query, args.docs_dir, call_llm))
            return
        result = query(args.query, call_llm=call_llm, db_path=args.db_path)
        print(json.dumps(result, indent=2) if args.json else result["answer"])


if __name__ == "__main__":
    main()

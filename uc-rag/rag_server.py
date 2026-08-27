"""
UC-RAG — RAG Server
rag_server.py

RAG implementation with sentence-aware chunking, cosine distance metric in ChromaDB,
and context-grounded response generation.
"""

import argparse
import os
import re
import sys
import time

# --- SKILL: chunk_documents ---
def chunk_documents(docs_dir: str, max_tokens: int = 180) -> list[dict]:
    """
    Load all .txt files from docs_dir.
    Split each into chunks of max_tokens, respecting sentence boundaries.
    Return list of: {doc_name, chunk_index, text}
    """
    results = []
    if not os.path.exists(docs_dir):
        raise FileNotFoundError(f"Documents directory not found: {docs_dir}")
        
    for fname in sorted(os.listdir(docs_dir)):
        if not fname.endswith(".txt"):
            continue
        path = os.path.join(docs_dir, fname)
        with open(path, encoding="utf-8") as f:
            text = f.read()
            
        # Split on sentence boundaries
        sentences = re.split(r'(?<=[.!?])\s+', text.strip())
        sentences = [s.strip() for s in sentences if s.strip()]
        
        chunks = []
        current_chunk = []
        current_word_count = 0
        
        for sentence in sentences:
            sentence_words = len(sentence.split())
            if current_word_count + sentence_words > max_tokens and current_chunk:
                chunks.append(" ".join(current_chunk))
                current_chunk = [sentence]
                current_word_count = sentence_words
            else:
                current_chunk.append(sentence)
                current_word_count += sentence_words
        if current_chunk:
            chunks.append(" ".join(current_chunk))
            
        for i, chunk_text in enumerate(chunks):
            results.append({
                "doc_name": fname,
                "chunk_index": i,
                "text": chunk_text,
                "id": f"{fname}::chunk_{i}"
            })
    return results


# --- SKILL: retrieve_and_answer ---
def retrieve_and_answer(
    query: str,
    collection,          # ChromaDB collection
    embedder,            # SentenceTransformer model
    llm_call,            # callable: (prompt: str) -> str
    top_k: int = 3,
    threshold: float = 0.6,
) -> dict:
    """
    Embed query, retrieve top_k chunks from ChromaDB.
    Filter chunks below threshold.
    If no chunks pass threshold, return refusal template.
    Otherwise call llm with retrieved chunks as context only.
    Return: {answer, cited_chunks: [{doc_name, chunk_index, score}]}
    """
    query_embedding = embedder.encode([query]).tolist()
    
    results = collection.query(
        query_embeddings=query_embedding,
        n_results=top_k,
        include=["documents", "metadatas", "distances"]
    )
    
    docs = results["documents"][0]
    metadatas = results["metadatas"][0]
    distances = results["distances"][0]
    
    # Cosine distance space: similarity = 1.0 - distance
    passing = []
    for doc, meta, dist in zip(docs, metadatas, distances):
        sim = 1.0 - dist
        if sim >= threshold:
            passing.append((doc, meta, sim))
            
    cited_chunks = [
        {
            "doc_name": meta["doc_name"],
            "chunk_index": meta["chunk_index"],
            "score": round(sim, 3),
            "text": doc[:200] + "..." if len(doc) > 200 else doc
        }
        for doc, meta, sim in passing
    ]
    
    if not passing:
        sources = ", ".join(
            f"{m['doc_name']}::chunk_{m['chunk_index']}"
            for m in metadatas
        ) or "none"
        refusal_msg = (
            f"This question is not covered in the retrieved policy documents. "
            f"Retrieved chunks: {sources}. "
            f"Please contact the relevant department for guidance."
        )
        return {
            "answer": refusal_msg,
            "cited_chunks": [],
            "refused": True
        }
        
    # Ground the response strictly within the retrieved context
    context_blocks = "\n\n".join(
        f"[Source: {meta['doc_name']}, chunk {meta['chunk_index']}]\n{doc}"
        for doc, meta, sim in passing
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
        answer = "Retrieved context (no LLM configured):\n\n" + "\n\n---\n\n".join(
            f"[{meta['doc_name']}, chunk {meta['chunk_index']}]:\n{doc}"
            for doc, meta, _ in passing
        )
    else:
        answer = llm_call(prompt)
        
    return {
        "answer": answer,
        "cited_chunks": cited_chunks,
        "refused": False
    }


# --- INDEX BUILDER ---
def build_index(docs_dir: str, db_path: str = "./chroma_db"):
    """
    Chunk all documents and store embeddings in ChromaDB with cosine distance metric.
    """
    import chromadb
    from sentence_transformers import SentenceTransformer
    
    embedder = SentenceTransformer("all-MiniLM-L6-v2")
    chunks = chunk_documents(docs_dir, max_tokens=180)
    
    client = chromadb.PersistentClient(path=db_path)
    try:
        client.delete_collection("policy_docs")
    except Exception:
        pass
        
    collection = client.create_collection(
        name="policy_docs",
        metadata={"hnsw:space": "cosine"}
    )
    
    print(f"Indexing {len(chunks)} chunks into ChromaDB...")
    ids = [c["id"] for c in chunks]
    texts = [c["text"] for c in chunks]
    metadatas = [{"doc_name": c["doc_name"], "chunk_index": c["chunk_index"]} for c in chunks]
    embeddings = embedder.encode(texts, show_progress_bar=True).tolist()
    
    collection.add(ids=ids, documents=texts, metadatas=metadatas, embeddings=embeddings)
    print(f"Index built successfully at {db_path}.")


# --- NAIVE MODE ---
def naive_query(query: str, docs_dir: str, llm_call):
    """
    Load all documents into context without retrieval.
    """
    full_text = []
    for fname in sorted(os.listdir(docs_dir)):
        if not fname.endswith(".txt"):
            continue
        path = os.path.join(docs_dir, fname)
        with open(path, encoding="utf-8") as f:
            text = f.read()
        full_text.append(f"=== Document: {fname} ===\n{text}")
        
    context = "\n\n".join(full_text)
    prompt = (
        f"Answer the query based on the following documents:\n\n"
        f"Context:\n{context}\n\n"
        f"Question: {query}\n\n"
        f"Answer:"
    )
    return llm_call(prompt)


# --- PUBLIC QUERY INTERFACE (called by UC-MCP) ---
def query(question: str, llm_call=None) -> dict:
    """
    Public interface for UC-MCP to call.
    Returns {answer, cited_chunks, refused}
    """
    import chromadb
    from sentence_transformers import SentenceTransformer
    
    db_path = os.path.join(os.path.dirname(__file__), "./chroma_db")
    client = chromadb.PersistentClient(path=db_path)
    collection = client.get_collection("policy_docs")
    embedder = SentenceTransformer("all-MiniLM-L6-v2")
    
    return retrieve_and_answer(question, collection, embedder, llm_call)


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
            import chromadb
            from sentence_transformers import SentenceTransformer
            sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../uc-mcp"))
            from llm_adapter import call_llm
            
            client = chromadb.PersistentClient(path=args.db_path)
            try:
                collection = client.get_collection("policy_docs")
            except Exception:
                print("Error: Index not built. Run with --build-index first.")
                sys.exit(1)
                
            embedder = SentenceTransformer("all-MiniLM-L6-v2")
            result = retrieve_and_answer(args.query, collection, embedder, call_llm)
            
            print(f"\nAnswer:\n{result['answer']}")
            if result.get("cited_chunks"):
                print("\nSources:")
                for c in result["cited_chunks"]:
                    print(f"  [{c['doc_name']}, chunk {c['chunk_index']}] score={c['score']}")
            if result.get("refused"):
                print("\n[REFUSED — no chunks above threshold]")


if __name__ == "__main__":
    main()

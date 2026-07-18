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

# --- SKILL: chunk_documents ---
def chunk_documents(docs_dir: str, max_tokens: int = 400) -> list[dict]:
    """
    Load all .txt files from docs_dir.
    Split each into chunks of max_tokens, respecting sentence boundaries.
    Return list of: {doc_name, chunk_index, text, id}

    Failure mode to prevent:
    - Never split mid-sentence (chunk boundary failure)
    - Never exceed max_tokens per chunk
    """
    all_chunks = []

    # Gather and sort .txt files for deterministic ordering
    txt_files = sorted(
        f for f in os.listdir(docs_dir) if f.endswith(".txt")
    )

    if not txt_files:
        print(f"Warning: No .txt files found in {docs_dir}")
        return all_chunks

    for filename in txt_files:
        filepath = os.path.join(docs_dir, filename)
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                text = f.read()
        except (IOError, OSError) as e:
            print(f"Warning: Could not read {filename}: {e}")
            continue

        # Split on sentence boundaries: ". " or ".\n"
        # re.split keeps the delimiter out, so we re-attach the period
        raw_parts = re.split(r'\.\s', text)
        sentences = []
        for i, part in enumerate(raw_parts):
            part = part.strip()
            if not part:
                continue
            # Re-attach the period to every part except the last
            # (the last part retains its own ending punctuation)
            if i < len(raw_parts) - 1:
                part = part + "."
            sentences.append(part)

        # Accumulate sentences into chunks without exceeding max_tokens
        chunk_index = 0
        current_sentences = []
        current_token_count = 0

        for sentence in sentences:
            sentence_tokens = len(sentence.split())

            # If a single sentence exceeds max_tokens, it becomes its own chunk
            if sentence_tokens > max_tokens:
                # Flush any accumulated sentences first
                if current_sentences:
                    chunk_text = " ".join(current_sentences)
                    all_chunks.append({
                        "doc_name": filename,
                        "chunk_index": chunk_index,
                        "text": chunk_text,
                        "id": f"{filename}::chunk_{chunk_index}",
                    })
                    chunk_index += 1
                    current_sentences = []
                    current_token_count = 0

                # Add the oversized sentence as its own chunk
                all_chunks.append({
                    "doc_name": filename,
                    "chunk_index": chunk_index,
                    "text": sentence,
                    "id": f"{filename}::chunk_{chunk_index}",
                })
                chunk_index += 1
                continue

            # Would adding this sentence exceed the limit?
            if current_token_count + sentence_tokens > max_tokens:
                # Flush current chunk
                chunk_text = " ".join(current_sentences)
                all_chunks.append({
                    "doc_name": filename,
                    "chunk_index": chunk_index,
                    "text": chunk_text,
                    "id": f"{filename}::chunk_{chunk_index}",
                })
                chunk_index += 1
                current_sentences = []
                current_token_count = 0

            current_sentences.append(sentence)
            current_token_count += sentence_tokens

        # Flush remaining sentences for this document
        if current_sentences:
            chunk_text = " ".join(current_sentences)
            all_chunks.append({
                "doc_name": filename,
                "chunk_index": chunk_index,
                "text": chunk_text,
                "id": f"{filename}::chunk_{chunk_index}",
            })

    print(f"Chunked {len(txt_files)} documents into {len(all_chunks)} chunks")
    return all_chunks


# --- SKILL: retrieve_and_answer ---
REFUSAL_TEMPLATE = (
    "This question is not covered in the retrieved policy documents. "
    "Retrieved chunks: {sources}. "
    "Please contact the relevant department for guidance."
)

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
    Return: {answer, cited_chunks: [{doc_name, chunk_index, score}], refused}

    Failure modes to prevent:
    - Answer outside retrieved context
    - Cross-document blending
    - No citation
    """
    # Step 1: Embed the query
    query_embedding = embedder.encode(query).tolist()

    # Step 2: Retrieve top_k chunks from ChromaDB
    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=top_k,
        include=["documents", "metadatas", "distances"],
    )

    distances = results["distances"][0]
    documents = results["documents"][0]
    metadatas = results["metadatas"][0]
    ids = results["ids"][0]

    # Step 3: Convert L2 distance to cosine similarity and filter
    passing_chunks = []
    for i, dist in enumerate(distances):
        similarity = 1 - (dist / 2)
        if similarity >= threshold:
            passing_chunks.append({
                "doc_name": metadatas[i]["doc_name"],
                "chunk_index": metadatas[i]["chunk_index"],
                "score": round(similarity, 4),
                "text": documents[i],
                "id": ids[i],
            })

    # Step 4: If no chunks pass — return refusal template
    all_sources = [ids[i] for i in range(len(ids))]
    if not passing_chunks:
        return {
            "answer": REFUSAL_TEMPLATE.format(sources=", ".join(all_sources)),
            "cited_chunks": [],
            "refused": True,
        }

    # Step 5: Build prompt with retrieved chunks as context only
    context_blocks = []
    cited_chunks = []
    for chunk in passing_chunks:
        context_blocks.append(
            f"[Source: {chunk['doc_name']}, Chunk {chunk['chunk_index']}]\n"
            f"{chunk['text']}"
        )
        cited_chunks.append({
            "doc_name": chunk["doc_name"],
            "chunk_index": chunk["chunk_index"],
            "score": chunk["score"],
        })

    context_str = "\n\n---\n\n".join(context_blocks)

    prompt = (
        "You are a municipal policy assistant. Answer the question using ONLY "
        "the information in the retrieved policy chunks below. Do NOT add any "
        "information from general knowledge or outside the provided context.\n\n"
        "RULES:\n"
        "- Use only information present in the chunks below.\n"
        "- Cite the source document name and chunk index for every claim.\n"
        "- If the chunks do not contain enough information to answer, say so.\n"
        "- Never merge or blend information from different policy documents "
        "into a single answer. Present each document's information separately.\n\n"
        f"RETRIEVED CONTEXT:\n{context_str}\n\n"
        f"QUESTION: {query}\n\n"
        "ANSWER (cite sources):"
    )

    # Step 6: Call LLM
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
    from sentence_transformers import SentenceTransformer
    import chromadb

    # Step 1: Chunk documents
    print("Step 1/3: Chunking documents...")
    chunks = chunk_documents(docs_dir)
    if not chunks:
        print("Error: No chunks produced. Check docs_dir path.")
        return

    # Step 2: Load embedding model
    print("Step 2/3: Loading embedding model (all-MiniLM-L6-v2)...")
    embedder = SentenceTransformer("all-MiniLM-L6-v2")

    # Step 3: Store in ChromaDB
    print("Step 3/3: Storing embeddings in ChromaDB...")
    client = chromadb.PersistentClient(path=db_path)

    # Delete existing collection if it exists, then recreate
    try:
        client.delete_collection("policy_docs")
        print("  Deleted existing 'policy_docs' collection.")
    except Exception:
        pass  # Collection doesn't exist yet
    collection = client.create_collection(
        name="policy_docs",
        metadata={"hnsw:space": "cosine"},
    )

    # Embed all chunk texts
    texts = [c["text"] for c in chunks]
    print(f"  Embedding {len(texts)} chunks...")
    embeddings = embedder.encode(texts, show_progress_bar=True).tolist()

    # Add to collection
    collection.add(
        ids=[c["id"] for c in chunks],
        embeddings=embeddings,
        documents=texts,
        metadatas=[
            {"doc_name": c["doc_name"], "chunk_index": c["chunk_index"]}
            for c in chunks
        ],
    )

    print(f"Done. Indexed {collection.count()} chunks into '{db_path}/policy_docs'.")


# --- NAIVE MODE (run this first to see failure modes) ---
def naive_query(query: str, docs_dir: str, llm_call):
    """
    Load all documents into context without retrieval.
    Run this BEFORE building your RAG pipeline to observe the failure modes.
    """
    raise NotImplementedError(
        "Implement naive_query using your AI tool.\n"
        "Hint: load all .txt files, concatenate, pass to LLM with query. "
        "No chunking, no retrieval, no enforcement."
    )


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
            # Import LLM adapter from uc-mcp
            sys.path.insert(0, "../uc-mcp")
            from llm_adapter import call_llm
            result = naive_query(args.query, args.docs_dir, call_llm)
            print(f"\nNaive answer:\n{result}")
        else:
            # Full RAG query
            from sentence_transformers import SentenceTransformer
            import chromadb

            sys.path.insert(0, "../uc-mcp")
            from llm_adapter import call_llm

            print("Loading embedding model...")
            embedder = SentenceTransformer("all-MiniLM-L6-v2")

            client = chromadb.PersistentClient(path=args.db_path)
            collection = client.get_collection("policy_docs")

            print(f"Querying: {args.query}\n")
            result = retrieve_and_answer(
                query=args.query,
                collection=collection,
                embedder=embedder,
                llm_call=call_llm,
            )

            if result["refused"]:
                print(f"REFUSED:\n{result['answer']}")
            else:
                print(f"Answer:\n{result['answer']}\n")
                print("Cited chunks:")
                for c in result["cited_chunks"]:
                    print(f"  - {c['doc_name']} chunk {c['chunk_index']} "
                          f"(similarity: {c['score']})")


if __name__ == "__main__":
    main()

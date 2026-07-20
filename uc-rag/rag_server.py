"""
UC-RAG — RAG Server
rag_server.py

Chunks the CMC policy documents, embeds them with sentence-transformers,
stores vectors in ChromaDB, retrieves relevant chunks per query, and
answers using only retrieved context — per uc-rag/agents.md enforcement.

Run:
    python3 rag_server.py --build-index
    python3 rag_server.py --query "your question here"
    python3 rag_server.py --naive --query "your question here"

Stack:
  pip3 install sentence-transformers chromadb
  LLM: set GEMINI_API_KEY, or edit ../uc-mcp/llm_adapter.py
"""

import argparse
import glob
import os
import re
import sys

import chromadb

# Windows consoles default to cp1252, which cannot print the box-drawing
# characters used in the policy documents — force UTF-8 stdout/stderr.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

MODEL_NAME = "all-MiniLM-L6-v2"
COLLECTION_NAME = "policy_docs"

# Absolute, not relative to cwd — this module is imported by uc-mcp/mcp_server.py
# from a different working directory, and a relative "./chroma_db" would
# silently resolve against uc-mcp/ instead of uc-rag/ in that case.
DEFAULT_DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chroma_db")

REFUSAL_TEMPLATE = (
    "This question is not covered in the retrieved policy documents. "
    "Retrieved chunks: {sources}. "
    "Please contact the relevant department for guidance."
)

_embedder = None


def get_embedder():
    """Load the sentence-transformers embedder once and reuse it."""
    global _embedder
    if _embedder is None:
        from sentence_transformers import SentenceTransformer
        print("[rag_server] Loading embedder (first run only)...")
        _embedder = SentenceTransformer(MODEL_NAME)
    return _embedder


def get_collection(db_path: str = DEFAULT_DB_PATH):
    """Open the ChromaDB collection built by --build-index, or None if missing."""
    client = chromadb.PersistentClient(path=db_path)
    try:
        return client.get_collection(COLLECTION_NAME)
    except Exception:
        return None


# --- SKILL: chunk_documents ---
# The policy documents mark each numbered section with a "═" separator line
# followed by a heading — e.g. "5. LEAVE WITHOUT PAY (LWP)". Chunking on
# these section boundaries (rather than packing sentences up toward the
# 400-token cap) keeps each chunk topically focused, which is what makes
# retrieval actually work: a chunk that blends 4-5 unrelated sections has
# much lower embedding similarity to any single-topic query than a chunk
# scoped to one section, even though both respect the sentence boundary rule.
_SECTION_PATTERN = re.compile(
    r"═{5,}\s*\n([^\n]+)\n═{5,}\s*\n(.*?)(?=\n═{5,}|\Z)", re.DOTALL
)


def _split_sentences(text: str) -> list[str]:
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    return [s.strip() for s in sentences if s.strip()]


def _sentence_aware_split(text: str, max_tokens: int) -> list[str]:
    """Accumulate sentences up to max_tokens, never splitting mid-sentence."""
    sentences = _split_sentences(text)
    chunks, current, count = [], [], 0
    for sentence in sentences:
        words = len(sentence.split())
        if current and count + words > max_tokens:
            chunks.append(" ".join(current))
            current, count = [sentence], words
        else:
            current.append(sentence)
            count += words
    if current:
        chunks.append(" ".join(current))
    return chunks


def chunk_documents(docs_dir: str, max_tokens: int = 400) -> list[dict]:
    """
    Load all .txt files from docs_dir.
    Split each into chunks along section boundaries, and further split any
    section exceeding max_tokens on sentence boundaries.
    Return list of: {doc_name, chunk_index, text}

    Failure mode to prevent:
    - Never split mid-sentence (chunk boundary failure)
    - Never exceed max_tokens per chunk
    - Never dilute a chunk across unrelated sections (wrong retrieval)
    """
    if not os.path.isdir(docs_dir):
        raise FileNotFoundError(f"Policy documents directory not found: {docs_dir}")

    txt_files = sorted(glob.glob(os.path.join(docs_dir, "*.txt")))
    if not txt_files:
        raise FileNotFoundError(f"No .txt policy documents found in: {docs_dir}")

    results = []
    for path in txt_files:
        doc_name = os.path.basename(path)
        try:
            text = open(path, encoding="utf-8").read()
        except OSError as e:
            print(f"[rag_server] WARNING: could not read {doc_name} ({e}) — skipped.", file=sys.stderr)
            continue

        sections = list(_SECTION_PATTERN.finditer(text))
        chunk_texts = []
        for match in sections:
            heading, body = match.group(1).strip(), match.group(2).strip()
            if not body:
                continue
            section_text = f"{heading}\n{body}"
            if len(section_text.split()) <= max_tokens:
                chunk_texts.append(section_text)
            else:
                for sub in _sentence_aware_split(body, max_tokens - len(heading.split())):
                    chunk_texts.append(f"{heading}\n{sub}")

        if not chunk_texts:
            # No "═" section markers found — fall back to plain sentence chunking.
            chunk_texts = _sentence_aware_split(text, max_tokens)

        for i, chunk_text in enumerate(chunk_texts):
            results.append({
                "doc_name": doc_name,
                "chunk_index": i,
                "text": chunk_text,
                "id": f"{doc_name}::chunk_{i}",
            })

    return results


# --- SKILL: retrieve_and_answer ---
def retrieve_and_answer(
    query: str,
    collection,          # ChromaDB collection
    embedder,            # SentenceTransformer model
    llm_call,            # callable: (prompt: str) -> str
    top_k: int = 3,
    threshold: float = 0.3,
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
    query_embedding = embedder.encode([query]).tolist()
    results = collection.query(
        query_embeddings=query_embedding,
        n_results=top_k,
        include=["documents", "metadatas", "distances"],
    )

    docs = results["documents"][0]
    metadatas = results["metadatas"][0]
    distances = results["distances"][0]

    # Collection is created with hnsw:space="cosine" (see build_index), so
    # ChromaDB's distance is cosine distance: similarity = 1 - distance.
    # Threshold calibrated at 0.3, not the README's suggested 0.6: measured
    # against the reference queries, all-MiniLM-L6-v2 cosine similarity for
    # genuinely relevant section-scoped chunks lands at 0.37-0.77, while the
    # out-of-scope reference query ("flexible working culture") tops out at
    # 0.21. 0.6 would wrongly refuse in-scope queries; 0.3 cleanly separates
    # both classes with margin on this corpus + model.
    passing = [
        (doc, meta, 1.0 - dist)
        for doc, meta, dist in zip(docs, metadatas, distances)
        if (1.0 - dist) >= threshold
    ]

    if not passing:
        sources = ", ".join(
            f"{m['doc_name']}::chunk_{m['chunk_index']}" for m in metadatas
        ) or "none"
        return {
            "answer": REFUSAL_TEMPLATE.format(sources=sources),
            "cited_chunks": [],
            "refused": True,
        }

    cited_chunks = [
        {"doc_name": m["doc_name"], "chunk_index": m["chunk_index"], "score": round(score, 3)}
        for _, m, score in passing
    ]

    # Group by document so cross-document contributions stay distinguishable
    # (enforcement rule 5 — never blend two documents into one claim).
    by_doc: dict[str, list[str]] = {}
    for doc, meta, _ in passing:
        block = f"[chunk {meta['chunk_index']}] {doc}"
        by_doc.setdefault(meta["doc_name"], []).append(block)

    context_blocks = "\n\n".join(
        f"[Source: {doc_name}]\n" + "\n".join(blocks)
        for doc_name, blocks in by_doc.items()
    )

    prompt = (
        "Answer the following question using ONLY the provided context. "
        "Do not use any information outside the context. "
        "If the context comes from more than one document, keep each "
        "document's contribution separate and cite it individually. "
        "Cite the source document name and chunk index for every claim.\n\n"
        f"Context:\n{context_blocks}\n\n"
        f"Question: {query}\n\n"
        "Answer:"
    )

    answer = llm_call(prompt)

    return {"answer": answer, "cited_chunks": cited_chunks, "refused": False}


# --- INDEX BUILDER ---
def build_index(docs_dir: str, db_path: str = DEFAULT_DB_PATH):
    """
    Chunk all documents and store embeddings in ChromaDB.
    Called once before querying.
    """
    embedder = get_embedder()
    chunks = chunk_documents(docs_dir)

    client = chromadb.PersistentClient(path=db_path)
    try:
        client.delete_collection(COLLECTION_NAME)
    except Exception:
        pass
    collection = client.create_collection(
        COLLECTION_NAME, metadata={"hnsw:space": "cosine"}
    )

    doc_count = len(set(c["doc_name"] for c in chunks))
    print(f"[rag_server] Indexing {len(chunks)} chunks from {doc_count} documents...")

    ids = [c["id"] for c in chunks]
    texts = [c["text"] for c in chunks]
    metadatas = [{"doc_name": c["doc_name"], "chunk_index": c["chunk_index"]} for c in chunks]
    embeddings = embedder.encode(texts, show_progress_bar=True).tolist()

    collection.add(ids=ids, documents=texts, metadatas=metadatas, embeddings=embeddings)
    print(f"[rag_server] Index built at {db_path}")


# --- NAIVE MODE (run this first to see failure modes) ---
def naive_query(query: str, docs_dir: str, llm_call):
    """
    Load all documents into context without retrieval.
    Run this BEFORE building your RAG pipeline to observe the failure modes.
    """
    txt_files = sorted(glob.glob(os.path.join(docs_dir, "*.txt")))
    all_text = "\n\n".join(
        f"=== {os.path.basename(p)} ===\n{open(p, encoding='utf-8').read()}"
        for p in txt_files
    )
    prompt = (
        "Answer the following question using the documents below.\n\n"
        f"{all_text}\n\n"
        f"Question: {query}\n\nAnswer:"
    )
    return llm_call(prompt)


# --- PUBLIC QUERY INTERFACE (called by UC-MCP) ---
def query(question: str, llm_call=None, db_path: str = DEFAULT_DB_PATH) -> dict:
    """
    Public interface for UC-MCP (mcp_server.py imports `query` from this
    module). Opens the pre-built index and runs retrieve_and_answer.
    Returns {answer, cited_chunks, refused}.
    """
    collection = get_collection(db_path)
    if collection is None:
        raise RuntimeError(
            f"RAG index not found at {db_path}. Run: python3 rag_server.py --build-index"
        )
    embedder = get_embedder()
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
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../uc-mcp"))
        from llm_adapter import call_llm

        if args.naive:
            result = naive_query(args.query, args.docs_dir, call_llm)
            print(f"\nNaive answer:\n{result}")
        else:
            collection = get_collection(args.db_path)
            if collection is None:
                print(f"[rag_server] Index not found at {args.db_path}. "
                      f"Run: python3 rag_server.py --build-index")
                sys.exit(1)
            embedder = get_embedder()
            result = retrieve_and_answer(args.query, collection, embedder, call_llm)

            print(f"\nAnswer:\n{result['answer']}")
            if result["cited_chunks"]:
                print("\nSources:")
                for c in result["cited_chunks"]:
                    print(f"  [{c['doc_name']}, chunk {c['chunk_index']}] score={c['score']}")
            if result["refused"]:
                print("\n[REFUSED — no chunks above threshold]")


if __name__ == "__main__":
    main()

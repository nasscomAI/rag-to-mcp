"""
UC-RAG — RAG Server

Sentence-aware chunking + ChromaDB retrieval + grounded answer generation.
Enforces the five rules in agents.md:

  1. Chunk size must not exceed 400 tokens. Never split mid-sentence.
  2. Every answer must cite the source document name and chunk index.
  3. If no retrieved chunk scores above similarity threshold 0.6 — output
     the refusal template. Never generate an answer from general knowledge.
  4. Answer must use only information present in the retrieved chunks.
  5. If the query spans two documents — retrieve from each separately.
     Never merge retrieved chunks from different documents into one answer.

Run commands:
  python rag_server.py --build-index
  python rag_server.py --query "Who approves leave without pay?"
  python rag_server.py --naive --query "Can I use my personal phone for work files?"
"""

import argparse
import os
import re
import sys

import chromadb
from chromadb.config import Settings
from sentence_transformers import SentenceTransformer

# ── CONFIG ──────────────────────────────────────────────────────────────────
DOCS_DIR    = os.path.join(os.path.dirname(__file__), "../data/policy-documents")
DB_PATH     = os.path.join(os.path.dirname(__file__), "./chroma_db")
COLLECTION  = "policy_docs"
MODEL_NAME  = "BAAI/bge-small-en-v1.5"
# bge requires the query instruction prefix for asymmetric retrieval.
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
MAX_TOKENS  = 400
TOP_K       = 3
THRESHOLD   = 0.6

REFUSAL_TEMPLATE = (
    "This question is not covered in the retrieved policy documents. "
    "Retrieved chunks: {sources}. "
    "Please contact the relevant department for guidance."
)

# ── EMBEDDER (loaded once) ───────────────────────────────────────────────────
_embedder = None
def get_embedder():
    global _embedder
    if _embedder is None:
        print("[rag_server] Loading embedder (first run only)...")
        _embedder = SentenceTransformer(MODEL_NAME)
    return _embedder

# ── CHROMA CLIENT ────────────────────────────────────────────────────────────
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


# ── SKILL: chunk_documents ───────────────────────────────────────────────────
def _is_rule_line(stripped: str) -> bool:
    return len(stripped) > 4 and all(ch == "\u2550" for ch in stripped)


def _split_sections(text: str) -> list[str]:
    """
    Split a policy document into header block + numbered sections. A section
    starts at a '═' rule line that is followed by a header like '3. WORK FROM
    HOME EQUIPMENT'; the header stays attached to its clauses in the same
    section so clause context is never separated from its title.
    """
    lines = text.split("\n")
    boundaries = []
    for i, line in enumerate(lines):
        if not _is_rule_line(line.strip()):
            continue
        j = i + 1
        while j < len(lines):
            nxt = lines[j].strip()
            if nxt == "" or _is_rule_line(nxt):
                j += 1
                continue
            break
        if j < len(lines) and re.match(r"\d+\.\s+[A-Z]", lines[j].strip()):
            boundaries.append(i)

    if not boundaries:
        return [text.strip()]
    sections = []
    start = 0
    for b in boundaries + [len(lines)]:
        part = "\n".join(lines[start:b])
        if part.strip():
            sections.append(part)
        start = b
    # Drop the '═' rule lines that remain inside section text.
    cleaned = []
    for section in sections:
        kept = [ln for ln in section.split("\n") if not _is_rule_line(ln.strip())]
        cleaned.append("\n".join(kept).strip())
    return [s for s in cleaned if s]


def _chunk_section(section: str, max_tokens: int = MAX_TOKENS) -> list[str]:
    """One section fits in max_tokens -> single chunk. Otherwise group whole
    clauses (lines starting with 'N.N ') until max_tokens is reached, never
    splitting a clause."""
    if len(section.split()) <= max_tokens:
        return [section]

    parts = re.split(r'(?=^\s*\d+\.\d+\s)', section, flags=re.M)
    chunks, current, count = [], [], 0
    for part in parts:
        if not part.strip():
            continue
        words = len(part.split())
        if count + words > max_tokens and current:
            chunks.append("\n".join(current))
            current, count = [part.strip()], words
        else:
            current.append(part.strip())
            count += words
    if current:
        chunks.append("\n".join(current))
    return chunks


def chunk_documents(docs_dir: str = DOCS_DIR) -> list[dict]:
    """Load all .txt files from docs_dir; return {doc_name, chunk_index, text, id}."""
    if not os.path.isdir(docs_dir):
        raise FileNotFoundError(f"Docs directory not found: {docs_dir}")
    results = []
    for fname in sorted(os.listdir(docs_dir)):
        if not fname.endswith(".txt"):
            continue
        path = os.path.join(docs_dir, fname)
        text = open(path, encoding="utf-8").read()
        for section in _split_sections(text):
            for chunk in _chunk_section(section):
                results.append({
                    "doc_name":    fname,
                    "chunk_index": len(results),
                    "text":        chunk,
                    "id":          f"{fname}::chunk_{len(results)}",
                })
    return results


# ── INDEX BUILDER ────────────────────────────────────────────────────────────
def build_index(docs_dir: str = DOCS_DIR, db_path: str = DB_PATH):
    """Embed all chunks and store them in ChromaDB (called once)."""
    global _client, _collection
    embedder = get_embedder()
    chunks = chunk_documents(docs_dir)

    _client = chromadb.PersistentClient(path=db_path)
    try:
        _client.delete_collection(COLLECTION)
    except Exception:
        pass
    # Cosine space: retrieval is by cosine similarity as required by the README.
    _collection = _client.create_collection(
        COLLECTION, metadata={"hnsw:space": "cosine"}
    )

    ids        = [c["id"]       for c in chunks]
    texts      = [c["text"]     for c in chunks]
    metadatas  = [{"doc_name": c["doc_name"], "chunk_index": c["chunk_index"]} for c in chunks]
    embeddings = embedder.encode(texts, show_progress_bar=True).tolist()

    _collection.add(ids=ids, documents=texts, metadatas=metadatas, embeddings=embeddings)
    print(f"[rag_server] Index built: {len(chunks)} chunks from "
          f"{len(set(c['doc_name'] for c in chunks))} documents at {db_path}")


# ── SKILL: retrieve_and_answer ───────────────────────────────────────────────
def retrieve_and_answer(
    query: str,
    llm_call=None,
    top_k: int = TOP_K,
    threshold: float = THRESHOLD,
) -> dict:
    """
    Embed query, retrieve top_k chunks, filter below threshold, answer from a
    single document only. Returns {answer, cited_chunks, refused}.
    """
    collection = get_collection()
    if collection is None:
        raise RuntimeError("Index not built. Run: python rag_server.py --build-index")

    embedder = get_embedder()
    query_embedding = embedder.encode([QUERY_PREFIX + query]).tolist()

    results = collection.query(
        query_embeddings=query_embedding,
        n_results=top_k,
        include=["documents", "metadatas", "distances"],
    )
    docs      = results["documents"][0]
    metadatas = results["metadatas"][0]
    distances = results["distances"][0]

    # Cosine space: ChromaDB returns cosine distances (1 - cosine similarity),
    # so a similarity >= threshold means distance <= (1 - threshold).
    distance_threshold = 1.0 - threshold
    passing = [
        (doc, meta, dist)
        for doc, meta, dist in zip(docs, metadatas, distances)
        if dist <= distance_threshold
    ]

    # Rule 3: nothing above threshold -> refusal template, no general knowledge.
    if not passing:
        sources = ", ".join(
            f"{m['doc_name']}::chunk_{m['chunk_index']}"
            for _, m, _ in zip(docs, metadatas, distances)
        ) or "none"
        return {
            "answer":       REFUSAL_TEMPLATE.format(sources=sources),
            "cited_chunks": [],
            "refused":      True,
        }

    # Rule 5: never merge chunks from different documents into one answer.
    by_doc = {}
    for doc, meta, dist in passing:
        by_doc.setdefault(meta["doc_name"], []).append((doc, meta, dist))
    if len(by_doc) > 1:
        best_doc = min(by_doc, key=lambda dn: min(d for _, _, d in by_doc[dn]))
        passing = by_doc[best_doc]
        print(f"[rag_server] Query matched multiple documents; answering from "
              f"'{best_doc}' only (no cross-document merging).")

    cited_chunks = [
        {
            "doc_name":    m["doc_name"],
            "chunk_index": m["chunk_index"],
            "score":       round(1.0 - d, 3),
            "text":        doc[:200] + "..." if len(doc) > 200 else doc,
        }
        for doc, m, d in passing
    ]

    # Rule 4: build the prompt from retrieved context only.
    context_blocks = "\n\n".join(
        f"[Source: {m['doc_name']}, chunk {m['chunk_index']}]\n{doc}"
        for doc, m, _ in passing
    )
    prompt = (
        "Answer the following question using ONLY the provided context. "
        "Do not use any information outside the context. "
        "If the answer is not in the context, say so explicitly. "
        "For every claim, cite the source document name and chunk index.\n\n"
        f"Context:\n{context_blocks}\n\n"
        f"Question: {query}\n\n"
        "Answer (cite source document and chunk for each claim):"
    )

    if llm_call is None:
        answer = (
            "Retrieved context (no LLM configured):\n\n" +
            "\n\n---\n\n".join(
                f"[{m['doc_name']}, chunk {m['chunk_index']}]:\n{doc}"
                for doc, m, _ in passing
            )
        )
    else:
        answer = llm_call(prompt)

    return {
        "answer":       answer,
        "cited_chunks": cited_chunks,
        "refused":      False,
    }


# ── PUBLIC QUERY INTERFACE (called by UC-MCP) ────────────────────────────────
def query(question: str, llm_call=None) -> dict:
    """Public interface for UC-MCP. Returns {answer, cited_chunks, refused}."""
    return retrieve_and_answer(question, llm_call=llm_call)


# ── NAIVE MODE (run this first to see failure modes) ─────────────────────────
def naive_query(query: str, docs_dir: str = DOCS_DIR, llm_call=None) -> str:
    """Load every document into context with no retrieval and no enforcement."""
    blocks = []
    for fname in sorted(os.listdir(docs_dir)):
        if fname.endswith(".txt"):
            text = open(os.path.join(docs_dir, fname), encoding="utf-8").read()
            blocks.append(f"===== {fname} =====\n{text}")
    full_context = "\n\n".join(blocks)
    prompt = (
        "Answer the following question using the documents below.\n\n"
        f"Documents:\n{full_context}\n\n"
        f"Question: {query}\n\n"
        "Answer:"
    )
    if llm_call is None:
        return full_context[:500] + ("..." if len(full_context) > 500 else "")
    return llm_call(prompt)


# ── MAIN ─────────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="UC-RAG RAG Server")
    parser.add_argument("--build-index", action="store_true",
                        help="Build ChromaDB index from policy documents")
    parser.add_argument("--query", type=str, help="Query the RAG server")
    parser.add_argument("--naive", action="store_true",
                        help="Run naive (no retrieval) mode to see failures")
    parser.add_argument("--docs-dir", type=str, default=DOCS_DIR,
                        help="Path to policy documents directory")
    parser.add_argument("--db-path", type=str, default=DB_PATH,
                        help="Path to ChromaDB storage directory")
    parser.add_argument("--json", action="store_true", help="Output as JSON")
    args = parser.parse_args()

    if not args.build_index and not args.query:
        parser.print_help()
        sys.exit(1)

    if args.build_index:
        print("Building index...")
        build_index(args.docs_dir, args.db_path)
        print("Index built. Run with --query to test.")

    if args.query:
        # LLM adapter lives in uc-mcp.
        llm_call = None
        try:
            sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../uc-mcp"))
            from llm_adapter import call_llm
            llm_call = call_llm
        except Exception:
            print("[rag_server] No LLM adapter found — returning retrieved chunks only.")

        if args.naive:
            print(f"\nNaive answer:\n{naive_query(args.query, args.docs_dir, llm_call)}")
        else:
            result = retrieve_and_answer(args.query, llm_call=llm_call)
            if args.json:
                import json
                print(json.dumps(result, indent=2))
            else:
                print(f"\nAnswer:\n{result['answer']}")
                if result["cited_chunks"]:
                    print("\nSources:")
                    for c in result["cited_chunks"]:
                        print(f"  [{c['doc_name']}, chunk {c['chunk_index']}] score={c['score']}")
                if result.get("refused"):
                    print("\n[REFUSED — no chunks above threshold]")


if __name__ == "__main__":
    main()

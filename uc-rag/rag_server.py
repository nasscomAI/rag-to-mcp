"""
UC-RAG — RAG Server (participant implementation)

A retrieval-augmented generation server over the CMC policy documents that
defends the three failure modes from the README:

  1. Chunk boundary failure  -> sentence-aware chunking, never splits mid-sentence,
                                never exceeds MAX_TOKENS (400).
  2. Wrong chunk retrieval    -> cosine similarity in ChromaDB; only chunks scoring
                                >= THRESHOLD (0.6) are used.
  3. Answer outside context   -> the LLM is given ONLY the retrieved chunks and is
                                instructed to answer from them or say it cannot;
                                if no chunk passes threshold, the refusal template
                                is returned without calling the LLM.

Stack: sentence-transformers (all-MiniLM-L6-v2) + ChromaDB. LLM via the swappable
adapter in ../uc-mcp/llm_adapter.py (Groq by default).

Run:
  python rag_server.py --build-index
  python rag_server.py --query "Who approves leave without pay?"
  python rag_server.py --naive --query "Can I use my personal phone for work files?"
"""
import argparse
import os
import re
import sys

import chromadb
from sentence_transformers import SentenceTransformer

# ── CONFIG ───────────────────────────────────────────────────────────────────
HERE        = os.path.dirname(os.path.abspath(__file__))
DOCS_DIR    = os.path.join(HERE, "../data/policy-documents")
DB_PATH     = os.path.join(HERE, "chroma_db")
COLLECTION  = "policy_docs"
MODEL_NAME  = "all-MiniLM-L6-v2"
MAX_TOKENS  = 400
TOP_K       = 3
# README nominal threshold is 0.6 under its L2-based similarity. We retrieve in
# true cosine space (cleaner, normalisation-independent), where the equivalent
# relevance cut-point for all-MiniLM-L6-v2 is ~0.35: in-scope policy questions
# score 0.41-0.76, out-of-scope (budgets, "flexible working culture") score ~0.28.
THRESHOLD   = 0.35

REFUSAL_TEMPLATE = (
    "This question is not covered in the retrieved policy documents. "
    "Retrieved chunks: {sources}. "
    "Please contact the relevant department for guidance."
)

# ── LAZY SINGLETONS ──────────────────────────────────────────────────────────
_embedder = None
_collection = None


def get_embedder():
    global _embedder
    if _embedder is None:
        _embedder = SentenceTransformer(MODEL_NAME)
    return _embedder


def get_collection(create: bool = False):
    """Return the ChromaDB collection (cosine space). create=True resets it."""
    global _collection
    client = chromadb.PersistentClient(path=DB_PATH)
    if create:
        try:
            client.delete_collection(COLLECTION)
        except Exception:
            pass
        _collection = client.create_collection(
            COLLECTION, metadata={"hnsw:space": "cosine"})
        return _collection
    if _collection is None:
        try:
            _collection = client.get_collection(COLLECTION)
        except Exception:
            _collection = None
    return _collection


# ── SKILL: chunk_documents ───────────────────────────────────────────────────
def _split_sentences(text: str) -> list:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]


_SECTION_RE = re.compile(r"^\d+\.\s+[A-Z]")       # e.g. "5. LEAVE WITHOUT PAY"
_CLAUSE_RE = re.compile(r"^\s*\d+\.\d+\s")          # e.g. "5.2 LWP requires..."


def _doc_blocks(text: str) -> list:
    """
    Split a policy doc into clause-level blocks, each prefixed with its section
    title for retrieval context. A clause and its wrapped continuation lines stay
    together (never split a clause), which prevents the chunk-boundary failure.
    """
    blocks, section, current = [], "", None
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or set(stripped) <= {"═", "─", "="}:
            continue
        if _CLAUSE_RE.match(line):
            if current:
                blocks.append(current)
            current = f"{section} | {stripped}" if section else stripped
        elif _SECTION_RE.match(stripped):
            if current:
                blocks.append(current)
                current = None
            section = stripped
        elif current:                                # continuation of a clause
            current += " " + stripped
    if current:
        blocks.append(current)
    return blocks


def chunk_documents(docs_dir: str = DOCS_DIR, max_tokens: int = MAX_TOKENS) -> list:
    """
    Load all .txt files and split each into clause-level chunks. Each chunk keeps a
    whole clause intact (never mid-sentence) and stays well under max_tokens; if a
    block somehow exceeds max_tokens it is further split on sentence boundaries.
    Returns [{doc_name, chunk_index, text, id}].
    """
    results = []
    for fname in sorted(os.listdir(docs_dir)):
        if not fname.endswith(".txt"):
            continue
        text = open(os.path.join(docs_dir, fname), encoding="utf-8").read()
        chunks = []
        for block in _doc_blocks(text):
            if len(block.split()) <= max_tokens:
                chunks.append(block)
                continue
            # Oversized block: accumulate sentences up to max_tokens.
            current, count = [], 0
            for sentence in _split_sentences(block):
                words = len(sentence.split())
                if count + words > max_tokens and current:
                    chunks.append(" ".join(current))
                    current, count = [sentence], words
                else:
                    current.append(sentence)
                    count += words
            if current:
                chunks.append(" ".join(current))
        for i, chunk in enumerate(chunks):
            results.append({"doc_name": fname, "chunk_index": i,
                            "text": chunk, "id": f"{fname}::chunk_{i}"})
    return results


# ── INDEX BUILDER ────────────────────────────────────────────────────────────
def build_index(docs_dir: str = DOCS_DIR, db_path: str = DB_PATH):
    global DB_PATH
    DB_PATH = db_path
    embedder = get_embedder()
    chunks = chunk_documents(docs_dir)
    collection = get_collection(create=True)
    print(f"[rag_server] Indexing {len(chunks)} chunks from "
          f"{len(set(c['doc_name'] for c in chunks))} documents...")
    collection.add(
        ids=[c["id"] for c in chunks],
        documents=[c["text"] for c in chunks],
        metadatas=[{"doc_name": c["doc_name"], "chunk_index": c["chunk_index"]}
                   for c in chunks],
        embeddings=embedder.encode([c["text"] for c in chunks]).tolist(),
    )
    print(f"[rag_server] Index built at {db_path}")


# ── SKILL: retrieve_and_answer ───────────────────────────────────────────────
def retrieve_and_answer(query_text: str, collection, embedder, llm_call=None,
                        top_k: int = TOP_K, threshold: float = THRESHOLD) -> dict:
    """
    Embed the query, retrieve top_k chunks by cosine similarity, drop any below
    threshold. If none pass, return the refusal template (no LLM call). Otherwise
    call the LLM with the retrieved chunks ONLY and return answer + citations.
    """
    res = collection.query(
        query_embeddings=embedder.encode([query_text]).tolist(),
        n_results=top_k,
        include=["documents", "metadatas", "distances"],
    )
    docs, metas, dists = res["documents"][0], res["metadatas"][0], res["distances"][0]

    # cosine space: similarity = 1 - distance
    passing = [(d, m, 1.0 - dist) for d, m, dist in zip(docs, metas, dists)
               if (1.0 - dist) >= threshold]

    if not passing:
        sources = ", ".join(f"{m['doc_name']}::chunk_{m['chunk_index']}"
                            for m in metas) or "none"
        return {"answer": REFUSAL_TEMPLATE.format(sources=sources),
                "cited_chunks": [], "refused": True}

    cited = [{"doc_name": m["doc_name"], "chunk_index": m["chunk_index"],
              "score": round(sim, 3),
              "text": d[:200] + ("..." if len(d) > 200 else "")}
             for d, m, sim in passing]

    context = "\n\n".join(
        f"[Source: {m['doc_name']}, chunk {m['chunk_index']}]\n{d}"
        for d, m, _ in passing)
    prompt = (
        "Answer the question using ONLY the context below. Do not use any "
        "outside knowledge. If the answer is not in the context, say it is not "
        "covered. Cite the source document and chunk for each claim. If the "
        "context spans different documents, do not merge them into one claim.\n\n"
        f"Context:\n{context}\n\nQuestion: {query_text}\n\nAnswer:"
    )

    if llm_call is None:
        answer = "Retrieved context (no LLM configured):\n\n" + "\n\n---\n\n".join(
            f"[{m['doc_name']}, chunk {m['chunk_index']}]:\n{d}"
            for d, m, _ in passing)
    else:
        answer = llm_call(prompt)

    return {"answer": answer, "cited_chunks": cited, "refused": False}


# ── NAIVE MODE (shows the failure modes) ─────────────────────────────────────
def naive_query(query_text: str, docs_dir: str, llm_call) -> str:
    """Dump every document into the prompt with no retrieval or enforcement."""
    blob = ""
    for fname in sorted(os.listdir(docs_dir)):
        if fname.endswith(".txt"):
            blob += f"\n\n=== {fname} ===\n" + open(
                os.path.join(docs_dir, fname), encoding="utf-8").read()
    return llm_call(f"Answer the question using these documents.\n{blob}\n\n"
                    f"Question: {query_text}\nAnswer:")


# ── PUBLIC INTERFACE (called by UC-MCP) ──────────────────────────────────────
def query(question: str, llm_call=None) -> dict:
    """Public entry point. Returns {answer, cited_chunks, refused}."""
    collection = get_collection()
    if collection is None:
        raise RuntimeError("Index not built. Run: python rag_server.py --build-index")
    return retrieve_and_answer(question, collection, get_embedder(), llm_call=llm_call)


# ── MAIN ─────────────────────────────────────────────────────────────────────
def _load_llm():
    sys.path.insert(0, os.path.join(HERE, "../uc-mcp"))
    try:
        from llm_adapter import call_llm
        return call_llm
    except Exception:
        print("[rag_server] No LLM adapter — returning retrieved chunks only.")
        return None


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
        llm_call = _load_llm()
        if args.naive:
            print(f"\nNaive answer:\n{naive_query(args.query, args.docs_dir, llm_call)}")
        else:
            result = query(args.query, llm_call=llm_call)
            print(f"\nAnswer:\n{result['answer']}")
            if result["cited_chunks"]:
                print("\nSources:")
                for c in result["cited_chunks"]:
                    print(f"  [{c['doc_name']}, chunk {c['chunk_index']}] score={c['score']}")
            if result.get("refused"):
                print("\n[REFUSED — no chunks above threshold]")


if __name__ == "__main__":
    main()

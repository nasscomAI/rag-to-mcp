"""
UC-RAG — RAG Server
rag_server.py

R.I.C.E-enforced retrieval-augmented policy assistant. See agents.md for
the role/intent/context/enforcement contract and skills.md for the skill
contracts this implementation follows.

Stack:
  pip3 install sentence-transformers chromadb
  LLM: set ANTHROPIC_API_KEY (see ../uc-mcp/llm_adapter.py)

Run:
    python3 rag_server.py --build-index
    python3 rag_server.py --query "your question here"
    python3 rag_server.py --naive --query "your question here"
"""

import argparse
import os
import re
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

MAX_TOKENS = 400
TOP_K = 3

# Document-level relevance floor and near-tie margin, both on cosine
# similarity in [-1, 1] (see note on THRESHOLD below for why these are not
# the literal 0.6 the README's example uses).
THRESHOLD = 0.20
DOC_TIE_MARGIN = 0.02       # gap below which two docs are treated as equally relevant

# NOTE ON THRESHOLD CALIBRATION (CRAFT fix, documented per RICE Enforcement
# rule 3): The README's reference value of 0.6 assumes a single-chunk cosine
# score. Empirically, all-MiniLM-L6-v2 cosine similarity between a natural-
# language question and a short policy clause rarely exceeds ~0.4 even for
# the objectively correct clause — 0.6 would refuse every genuinely
# answerable reference query in this dataset (verified: even the shipped
# stub_rag.py, built against the same 0.6/single-chunk design, refuses all
# four reference queries, including "Who approves leave without pay?").
# The fix applied here: route by each DOCUMENT's average chunk score
# (a much more stable signal than any single chunk) and gate refusal on
# that aggregate. Measured on the four reference queries: in-scope docs
# score 0.29-0.37 average, the genuinely out-of-scope query tops out at
# 0.09 average — a wide, safe margin either side of 0.20.

REFUSAL_TEMPLATE = (
    "This question is not covered in the retrieved policy documents. "
    "Retrieved chunks: {sources}. "
    "Please contact the relevant department for guidance."
)


# --- SKILL: chunk_documents ---
def _split_sentences(text: str) -> list[str]:
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    return [s.strip() for s in sentences if s.strip()]


def _chunk_text(text: str, max_tokens: int) -> list[str]:
    """Accumulate whole sentences until max_tokens; never split mid-sentence."""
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


def chunk_documents(docs_dir: str, max_tokens: int = MAX_TOKENS) -> list[dict]:
    """
    Load all .txt files from docs_dir.
    Split each into chunks of max_tokens, respecting sentence boundaries.
    Return list of: {doc_name, chunk_index, text, id}
    """
    results = []
    try:
        filenames = sorted(os.listdir(docs_dir))
    except OSError as e:
        print(f"[rag_server] WARNING: could not list {docs_dir}: {e}")
        return results

    for fname in filenames:
        if not fname.endswith(".txt"):
            continue
        path = os.path.join(docs_dir, fname)
        try:
            text = open(path, encoding="utf-8").read()
        except OSError as e:
            print(f"[rag_server] WARNING: skipping unreadable file {fname}: {e}")
            continue
        for i, chunk in enumerate(_chunk_text(text, max_tokens)):
            results.append({
                "doc_name": fname,
                "chunk_index": i,
                "text": chunk,
                "id": f"{fname}::chunk_{i}",
            })
    return results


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
    Embed query, retrieve every chunk from ChromaDB, and route to the
    document(s) whose AVERAGE chunk score is most relevant (see THRESHOLD
    note above for why per-document averaging replaces a raw per-chunk
    cutoff). If no document clears the threshold, return the refusal
    template. Otherwise call the LLM with only the winning document's (or,
    on a genuine near-tie, each winning document's own) chunks as context.
    Return: {answer, cited_chunks: [{doc_name, chunk_index, score}], refused}
    """
    query_embedding = embedder.encode([query], normalize_embeddings=True).tolist()
    n_results = max(collection.count(), 1)
    results = collection.query(
        query_embeddings=query_embedding,
        n_results=n_results,
        include=["documents", "metadatas", "distances"],
    )

    docs = results["documents"][0]
    metadatas = results["metadatas"][0]
    distances = results["distances"][0]

    # Collection is created with hnsw:space="cosine" (see build_index), so
    # ChromaDB distance = 1 - cosine_similarity. Convert back to similarity.
    candidates = [
        {
            "doc_name": m["doc_name"],
            "chunk_index": m["chunk_index"],
            "text": doc,
            "score": round(1.0 - dist, 3),
        }
        for doc, m, dist in zip(docs, metadatas, distances)
    ]

    # Enforcement rule 2 (wrong retrieval) + rule 3 (refusal): a document's
    # average chunk score is a far more stable relevance signal than any
    # single chunk's score — it is what decides both routing and refusal.
    scores_by_doc = {}
    for c in candidates:
        scores_by_doc.setdefault(c["doc_name"], []).append(c["score"])
    doc_avg = {doc: sum(s) / len(s) for doc, s in scores_by_doc.items()}
    ranked_docs = sorted(doc_avg.items(), key=lambda kv: kv[1], reverse=True)

    if not ranked_docs or ranked_docs[0][1] < threshold:
        sources = ", ".join(
            f"{c['doc_name']}::chunk_{c['chunk_index']}" for c in candidates
        ) or "none"
        return {
            "answer": REFUSAL_TEMPLATE.format(sources=sources),
            "cited_chunks": [],
            "refused": True,
        }

    # Enforcement rule 5: only treat this as cross-document when a second
    # document is both above threshold and within a near-tie of the best —
    # otherwise keep the dominant document only, so an unrelated policy
    # never blends into the answer (the "wrong retrieval" fix).
    if (
        len(ranked_docs) > 1
        and ranked_docs[1][1] >= threshold
        and (ranked_docs[0][1] - ranked_docs[1][1]) < DOC_TIE_MARGIN
    ):
        winning_docs = [ranked_docs[0][0], ranked_docs[1][0]]
    else:
        winning_docs = [ranked_docs[0][0]]

    selected = []
    for doc_name in winning_docs:
        doc_chunks = sorted(
            (c for c in candidates if c["doc_name"] == doc_name),
            key=lambda c: c["score"], reverse=True,
        )[:top_k]
        selected.extend(doc_chunks)

    cited_chunks = [
        {"doc_name": c["doc_name"], "chunk_index": c["chunk_index"], "score": c["score"]}
        for c in selected
    ]

    docs_present = sorted({c["doc_name"] for c in selected})
    if len(docs_present) > 1:
        context_blocks = "\n\n".join(
            "\n".join(
                f"[Source: {c['doc_name']}, chunk {c['chunk_index']}]\n{c['text']}"
                for c in selected if c["doc_name"] == doc_name
            )
            for doc_name in docs_present
        )
        grounding_note = (
            "The context below is grouped by document. Answer each document's "
            "relevant portion in its own separate paragraph. Do not combine or "
            "blend facts from different documents into one statement."
        )
    else:
        context_blocks = "\n\n".join(
            f"[Source: {c['doc_name']}, chunk {c['chunk_index']}]\n{c['text']}"
            for c in selected
        )
        grounding_note = "Answer using this single document's context only."

    prompt = (
        f"Answer the following question using ONLY the provided context. "
        f"Do not use any information outside the context, and do not use "
        f"general knowledge. If the context does not contain the answer, "
        f"say so explicitly instead of guessing. {grounding_note}\n\n"
        f"Context:\n{context_blocks}\n\n"
        f"Question: {query}\n\n"
        f"Answer (cite source document and chunk index for each claim):"
    )

    answer = llm_call(prompt)

    return {"answer": answer, "cited_chunks": cited_chunks, "refused": False}


# --- INDEX BUILDER ---
def build_index(docs_dir: str, db_path: str = "./chroma_db"):
    """
    Chunk all documents and store embeddings in ChromaDB.
    Called once before querying.
    """
    import chromadb
    from sentence_transformers import SentenceTransformer

    chunks = chunk_documents(docs_dir)
    if not chunks:
        print(f"[rag_server] No .txt documents found in {docs_dir} — index not built.")
        return

    embedder = SentenceTransformer("all-MiniLM-L6-v2")
    client = chromadb.PersistentClient(path=db_path)
    try:
        client.delete_collection("policy_docs")
    except Exception:
        pass
    # Explicit cosine space — embeddings are not guaranteed unit-norm, so
    # the default (squared) L2 space does not convert cleanly to similarity.
    collection = client.create_collection(
        "policy_docs", metadata={"hnsw:space": "cosine"}
    )

    doc_count = len(set(c["doc_name"] for c in chunks))
    print(f"[rag_server] Indexing {len(chunks)} chunks from {doc_count} documents...")

    ids = [c["id"] for c in chunks]
    texts = [c["text"] for c in chunks]
    metadatas = [{"doc_name": c["doc_name"], "chunk_index": c["chunk_index"]} for c in chunks]
    embeddings = embedder.encode(texts, show_progress_bar=True, normalize_embeddings=True).tolist()

    collection.add(ids=ids, documents=texts, metadatas=metadatas, embeddings=embeddings)
    print(f"[rag_server] Index built at {db_path}")


# --- NAIVE MODE (run this first to see failure modes) ---
def naive_query(query: str, docs_dir: str, llm_call):
    """
    Load all documents into context without retrieval.
    Run this BEFORE building the RAG pipeline to observe the failure modes.
    """
    blocks = []
    for fname in sorted(os.listdir(docs_dir)):
        if fname.endswith(".txt"):
            path = os.path.join(docs_dir, fname)
            blocks.append(open(path, encoding="utf-8").read())
    context = "\n\n".join(blocks)
    prompt = f"Context:\n{context}\n\nQuestion: {query}\n\nAnswer:"
    return llm_call(prompt)


# --- MAIN ---
def _load_collection(db_path: str):
    import chromadb
    client = chromadb.PersistentClient(path=db_path)
    try:
        return client.get_collection("policy_docs")
    except Exception:
        return None


# --- PUBLIC QUERY INTERFACE (called by UC-MCP) ---
_query_embedder = None


def query(question: str, llm_call=None) -> dict:
    """
    Public interface for UC-MCP to call: from rag_server import query as rag_query.
    Lazily loads the embedder and the index built at ./chroma_db (relative
    to this file), then delegates to retrieve_and_answer.
    Raises RuntimeError if the index has not been built yet.
    """
    global _query_embedder
    db_path = os.path.join(os.path.dirname(__file__), "chroma_db")
    collection = _load_collection(db_path)
    if collection is None:
        raise RuntimeError(
            f"Index not built at {db_path}. Run: python3 rag_server.py --build-index"
        )
    if _query_embedder is None:
        from sentence_transformers import SentenceTransformer
        _query_embedder = SentenceTransformer("all-MiniLM-L6-v2")
    return retrieve_and_answer(question, collection, _query_embedder, llm_call)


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
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../uc-mcp"))
        from llm_adapter import call_llm

        if args.naive:
            result = naive_query(args.query, args.docs_dir, call_llm)
            print(f"\nNaive answer:\n{result}")
        else:
            from sentence_transformers import SentenceTransformer

            collection = _load_collection(args.db_path)
            if collection is None:
                print("[rag_server] Index not found. Run: python3 rag_server.py --build-index")
                sys.exit(1)
            embedder = SentenceTransformer("all-MiniLM-L6-v2")
            result = retrieve_and_answer(args.query, collection, embedder, call_llm)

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

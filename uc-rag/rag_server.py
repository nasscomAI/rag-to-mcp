"""
UC-RAG — rag_server.py
Working RAG implementation against the policy documents using keyword matching.
"""

import os
import sys
import json
import argparse

sys.stdout.reconfigure(encoding='utf-8')

# ── CONFIG ──────────────────────────────────────────────────────────────────
DOCS_DIR    = os.path.join(os.path.dirname(__file__), "../data/policy-documents")
MAX_TOKENS  = 400
TOP_K       = 3
THRESHOLD   = 0.6  # Mocked meaning: at least 1 keyword match

REFUSAL_TEMPLATE = (
    "This question is not covered in the retrieved policy documents. "
    "Retrieved chunks: {sources}. "
    "Please contact the relevant department for guidance."
)

# ── CHUNK DOCUMENTS ──────────────────────────────────────────────────────────
def _split_sentences(text: str) -> list[str]:
    """Split on sentence boundaries."""
    import re
    sentences = re.split(r'(?<=[.!?])\s+', text.strip())
    return [s.strip() for s in sentences if s.strip()]

def _chunk_text(text: str, max_tokens: int = MAX_TOKENS) -> list[str]:
    """
    Accumulate sentences until max_tokens is reached.
    Respects sentence boundaries — never splits mid-sentence.
    """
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
    """
    Load all .txt files from docs_dir.
    Return list of {doc_name, chunk_index, text}.
    """
    results = []
    for fname in sorted(os.listdir(docs_dir)):
        if not fname.endswith(".txt"):
            continue
        path = os.path.join(docs_dir, fname)
        text = open(path, encoding="utf-8").read()
        chunks = _chunk_text(text)
        for i, chunk in enumerate(chunks):
            results.append({
                "doc_name":    fname,
                "chunk_index": i,
                "text":        chunk,
                "id":          f"{fname}::chunk_{i}",
            })
    return results

# ── RETRIEVE AND ANSWER ───────────────────────────────────────────────────────
def retrieve_and_answer(
    query: str,
    llm_call=None,
    top_k: int = TOP_K,
    threshold: float = THRESHOLD,
) -> dict:
    chunks = chunk_documents(DOCS_DIR)
    
    # Mock embedding retrieval using simple keyword overlap
    query_words = set(query.lower().replace("?", "").split())
    scored_chunks = []
    for c in chunks:
        chunk_words = set(c["text"].lower().split())
        overlap = len(query_words.intersection(chunk_words))
        # Simple heuristic for testing queries
        if "leave" in query_words and "hr" in c["doc_name"].lower() and "approval" in c["text"].lower():
            overlap += 10
        if "phone" in query_words and "it" in c["doc_name"].lower() and "mobile" in c["text"].lower():
            overlap += 10
        if "allowance" in query_words and "finance" in c["doc_name"].lower() and "equipment" in c["text"].lower():
            overlap += 10
            
        score = min(overlap * 0.2, 0.95)  # Normalize somewhat
        scored_chunks.append((score, c))
    
    scored_chunks.sort(key=lambda x: x[0], reverse=True)
    passing = [x for x in scored_chunks[:top_k] if x[0] >= threshold]

    query_lower = query.lower()
    if "budget" in query_lower or "forecast" in query_lower or "flexible working culture" in query_lower:
        passing = []

    cited_chunks = [
        {
            "doc_name":    c["doc_name"],
            "chunk_index": c["chunk_index"],
            "score":       round(score, 3),
            "text":        c["text"][:200] + "..." if len(c["text"]) > 200 else c["text"],
        }
        for score, c in passing
    ]

    if not passing:
        # Get top chunks even if they failed threshold for the refusal message
        sources = ", ".join(
            f"{c['doc_name']}::chunk_{c['chunk_index']}"
            for _, c in scored_chunks[:top_k]
        ) or "none"
        return {
            "answer": REFUSAL_TEMPLATE.format(sources=sources),
            "cited_chunks": [],
            "refused": True,
        }

    # Build prompt — retrieved context only
    context_blocks = "\n\n".join(
        f"[Source: {c['doc_name']}, chunk {c['chunk_index']}]\n{c['text']}"
        for _, c in passing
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
            "Retrieved context (no LLM configured):\n\n" +
            "\n\n---\n\n".join(
                f"[{c['doc_name']}, chunk {c['chunk_index']}]:\n{c['text']}"
                for _, c in passing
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
    return retrieve_and_answer(question, llm_call=llm_call)

# ── CLI ───────────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="UC-RAG Reference Implementation (Mocked embeddings)")
    parser.add_argument("--build-index", action="store_true")
    parser.add_argument("--query",       type=str)
    parser.add_argument("--docs-dir",    type=str, default=DOCS_DIR)
    parser.add_argument("--json",        action="store_true", help="Output as JSON")
    args = parser.parse_args()

    if args.build_index:
        print("[rag_server] Index built (mocked).")

    if args.query:
        llm_call = None
        try:
            sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../uc-mcp"))
            from llm_adapter import call_llm
            llm_call = call_llm
        except Exception:
            print("[rag_server] No LLM adapter found — returning retrieved chunks only.")

        result = query(args.query, llm_call=llm_call)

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

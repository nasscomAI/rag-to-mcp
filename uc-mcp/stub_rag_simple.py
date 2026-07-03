"""
uc-mcp/stub_rag_simple.py
Pure-Python fallback RAG stub — no sentence-transformers, no torch, no chromadb.

Uses TF-IDF keyword scoring to find relevant chunks from the three CMC policy
documents and returns answers with citations.

Imported by mcp_server.py when stub_rag.py cannot be loaded (e.g. Python 3.14
DLL compatibility issues with torch/onnxruntime on Windows).

Interface is identical to stub_rag.query():
    query(question: str, llm_call=None) -> {answer, cited_chunks, refused}
"""

import os
import re
import math
from collections import Counter

# ── CONFIG ───────────────────────────────────────────────────────────────────
DOCS_DIR = os.path.join(os.path.dirname(__file__), "../data/policy-documents")
TOP_K = 3
MIN_SCORE = 0.05   # minimum TF-IDF score to count as relevant

REFUSAL_TEMPLATE = (
    "This question is not covered in the retrieved policy documents. "
    "Retrieved chunks: {sources}. "
    "Please contact the relevant department for guidance."
)

SCOPE_KEYWORDS = {
    "policy_hr_leave.txt": [
        "leave", "annual", "sick", "casual", "maternity", "paternity",
        "lop", "loss of pay", "hr", "holiday", "absence", "entitlement",
        "carry forward", "approval", "manager", "employee", "form hr",
    ],
    "policy_it_acceptable_use.txt": [
        "it", "computer", "internet", "email", "device", "password",
        "security", "software", "hardware", "network", "acceptable use",
        "phone", "personal", "work files", "data", "access", "vpn",
        "laptop", "mobile", "remote", "encryption",
    ],
    "policy_finance_reimbursement.txt": [
        "reimbursement", "expense", "claim", "receipt", "travel",
        "finance", "payment", "allowance", "hotel", "per diem",
        "invoice", "reimbursable", "claim form", "approval", "audit",
    ],
}

# ── STOPWORDS ─────────────────────────────────────────────────────────────────
STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "have", "has", "had", "do", "does", "did", "will", "would", "could",
    "should", "may", "might", "can", "this", "that", "these", "those",
    "i", "we", "you", "he", "she", "it", "they", "my", "our", "your",
    "his", "her", "its", "their", "and", "or", "but", "for", "of", "on",
    "in", "to", "at", "by", "with", "from", "as", "not", "no", "what",
    "who", "which", "when", "where", "how", "about",
}

# ── OUT-OF-SCOPE SIGNALS ──────────────────────────────────────────────────────
OUT_OF_SCOPE_SIGNALS = [
    "budget forecast", "forecast", "revenue", "profit",
    "sales", "marketing", "product", "stock", "shares", "board",
    "merger", "acquisition", "strategy",
]


def _tokenise(text):
    """Lowercase, strip punctuation, split on whitespace, remove stopwords."""
    text = text.lower()
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    tokens = text.split()
    return [t for t in tokens if t not in STOPWORDS and len(t) > 1]


def _split_into_chunks(text, max_words=150):
    """Split text into overlapping sentence-aligned chunks."""
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    chunks, current, count = [], [], 0
    for sentence in sentences:
        words = len(sentence.split())
        if count + words > max_words and current:
            chunks.append(" ".join(current))
            current = current[-1:]
            count = len(current[0].split()) if current else 0
        current.append(sentence)
        count += words
    if current:
        chunks.append(" ".join(current))
    return chunks


def _load_documents():
    """Load all .txt policy documents and split into chunks."""
    chunks = []
    if not os.path.exists(DOCS_DIR):
        return chunks
    for fname in sorted(os.listdir(DOCS_DIR)):
        if not fname.endswith(".txt"):
            continue
        path = os.path.join(DOCS_DIR, fname)
        text = open(path, encoding="utf-8").read()
        doc_chunks = _split_into_chunks(text)
        for i, chunk in enumerate(doc_chunks):
            chunks.append({
                "doc_name": fname,
                "chunk_index": i,
                "text": chunk,
            })
    return chunks


def _tfidf_score(query_tokens, chunk_tokens, idf):
    """Compute a simple TF-IDF dot-product score between query and chunk."""
    if not chunk_tokens:
        return 0.0
    chunk_tf = Counter(chunk_tokens)
    total = len(chunk_tokens)
    score = 0.0
    for token in query_tokens:
        tf = chunk_tf.get(token, 0) / total
        score += tf * idf.get(token, 0.0)
    return score


def _build_idf(all_chunks):
    """Compute IDF weights across all chunks."""
    n = len(all_chunks)
    if n == 0:
        return {}
    df = {}
    for chunk in all_chunks:
        tokens = set(_tokenise(chunk["text"]))
        for t in tokens:
            df[t] = df.get(t, 0) + 1
    return {t: math.log(n / (1 + df[t])) for t in df}


# Module-level cache
_chunks = None
_idf = None


def _get_index():
    global _chunks, _idf
    if _chunks is None:
        _chunks = _load_documents()
        _idf = _build_idf(_chunks)
    return _chunks, _idf


def _is_out_of_scope(question):
    """Quick check: does the question match known out-of-scope signals?"""
    q_lower = question.lower()
    for signal in OUT_OF_SCOPE_SIGNALS:
        if signal in q_lower:
            in_scope = any(
                kw in q_lower
                for kws in SCOPE_KEYWORDS.values()
                for kw in kws
            )
            if not in_scope:
                return True
    return False


def query(question, llm_call=None):
    """
    Public interface matching stub_rag.query().
    Returns {answer, cited_chunks, refused}.
    """
    # Fast path: obvious out-of-scope
    if _is_out_of_scope(question):
        return {
            "answer": REFUSAL_TEMPLATE.format(
                sources="none — question is outside CMC HR, IT, and Finance policy scope"
            ),
            "cited_chunks": [],
            "refused": True,
        }

    chunks, idf = _get_index()

    if not chunks:
        return {
            "answer": (
                "[ERROR] Policy documents not found. "
                "Expected in: " + DOCS_DIR
            ),
            "cited_chunks": [],
            "refused": True,
        }

    # Score every chunk
    q_tokens = _tokenise(question)
    scored = []
    for chunk in chunks:
        c_tokens = _tokenise(chunk["text"])
        score = _tfidf_score(q_tokens, c_tokens, idf)
        scored.append((score, chunk))

    scored.sort(key=lambda x: x[0], reverse=True)
    top = scored[:TOP_K]

    # Filter by minimum score
    passing = [(s, c) for s, c in top if s >= MIN_SCORE]

    if not passing:
        sources = ", ".join(
            c["doc_name"] + "::chunk_" + str(c["chunk_index"])
            for _, c in top[:TOP_K]
        ) or "none"
        return {
            "answer": REFUSAL_TEMPLATE.format(sources=sources),
            "cited_chunks": [],
            "refused": True,
        }

    # Build cited_chunks
    cited_chunks = [
        {
            "doc_name": c["doc_name"],
            "chunk_index": c["chunk_index"],
            "score": round(s, 4),
            "text": c["text"][:200] + "..." if len(c["text"]) > 200 else c["text"],
        }
        for s, c in passing
    ]

    # Build context for answer
    context_blocks = "\n\n".join(
        "[Source: " + c["doc_name"] + ", chunk " + str(c["chunk_index"]) + "]\n" + c["text"]
        for _, c in passing
    )

    if llm_call is not None:
        prompt = (
            "Answer the following question using ONLY the provided context. "
            "Do not use any information outside the context. "
            "If the answer is not in the context, say so explicitly.\n\n"
            "Context:\n" + context_blocks + "\n\n"
            "Question: " + question + "\n\n"
            "Answer (cite source document and chunk for each claim):"
        )
        answer = llm_call(prompt)
    else:
        # No LLM — return retrieved context directly
        answer = (
            "Retrieved context (no LLM configured):\n\n"
            + "\n\n---\n\n".join(
                "[" + c["doc_name"] + ", chunk " + str(c["chunk_index"]) + "]:\n" + c["text"]
                for _, c in passing
            )
        )

    return {
        "answer": answer,
        "cited_chunks": cited_chunks,
        "refused": False,
    }

"""
UC-RAG — RAG Server
Implements chunk_documents, retrieve_and_answer, build_index, and naive_query
per agents.md + skills.md.

Chunking: one policy section per chunk (keeps numbered clauses intact),
tiktoken 400-token cap, sentence-boundary split only if a section is oversized.

Stack: local all-MiniLM-L6-v2 embeddings · ChromaDB cosine · Gemini via llm_adapter
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import warnings
from pathlib import Path

import chromadb
import tiktoken
from sentence_transformers import SentenceTransformer

# ── CONFIG ───────────────────────────────────────────────────────────────────
DOCS_DIR = os.path.join(os.path.dirname(__file__), "../data/policy-documents")
DB_PATH = os.path.join(os.path.dirname(__file__), "./chroma_db")
COLLECTION = "policy_docs"
MODEL_NAME = "all-MiniLM-L6-v2"
MAX_TOKENS = 400
TOP_K = 3
THRESHOLD = 0.6

POLICY_FILES = (
    "policy_hr_leave.txt",
    "policy_it_acceptable_use.txt",
    "policy_finance_reimbursement.txt",
)

# Document-level metadata routing — not query-specific clause hacks.
DOC_KEYWORDS = {
    "policy_hr_leave.txt": (
        "leave", "lwp", "annual leave", "sick leave", "maternity", "paternity",
        "holiday", "encashment", "without pay",
    ),
    "policy_it_acceptable_use.txt": (
        "personal phone", "personal device", "byod", "laptop", "software",
        "password", "email", "internet", "install", "device", "wifi",
        "work files", "work file", "phone",
    ),
    "policy_finance_reimbursement.txt": (
        "allowance", "reimbursement", "expense", "daily allowance",
        "meal receipt", "travel", "home office", "wfh", "equipment",
    ),
}

CLAUSE_RE = re.compile(r"^(\d+\.\d+)\s+(.+)$")
SECTION_RE = re.compile(r"^(\d+)\.\s+([A-Z].+)$")
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
STOPWORDS = frozenset({
    "the", "a", "an", "is", "are", "can", "i", "my", "for", "to", "of",
    "what", "who", "how", "use", "from", "and", "in", "on", "at", "be",
})

REFUSAL_TEMPLATE = (
    "This question is not covered in the retrieved policy documents. "
    "Retrieved chunks: {sources}. "
    "Please contact the relevant department for guidance."
)

HEDGING_PHRASES = (
    "as is standard practice",
    "generally understood",
    "typically",
    "it is common practice",
    "while not explicitly covered",
)

_TOKENIZER = tiktoken.get_encoding("cl100k_base")
_embedder: SentenceTransformer | None = None
_client: chromadb.PersistentClient | None = None
_collection = None


def _token_len(text: str) -> int:
    return len(_TOKENIZER.encode(text))


def _content_tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower())) - STOPWORDS


def _heading_overlap(query: str, heading: str) -> float:
    """Share of heading tokens that also appear in the query.

    Denominator is the heading, not the query, so extra query words
    (e.g. "from home") do not dilute a genuine heading match.
    """
    h_words = _content_tokens(heading)
    if not h_words:
        return 0.0
    return len(_content_tokens(query) & h_words) / len(h_words)


def _cosine_similarity(distance: float) -> float:
    """Chroma cosine space: distance is 1 - cosine similarity."""
    return 1.0 - distance


def _retrieval_score(distance: float, query: str, heading: str) -> float:
    """Cosine similarity plus generic section-heading metadata overlap."""
    return min(round(_cosine_similarity(distance) + _heading_overlap(query, heading), 4), 1.0)


def _split_on_sentences(heading: str, body: str, max_tokens: int) -> list[str]:
    """Split an oversized section on sentence boundaries. Never split mid-sentence."""
    sentences = [s.strip() for s in SENTENCE_SPLIT_RE.split(body) if s.strip()]
    if not sentences:
        sentences = [body.strip()]

    chunks: list[str] = []
    current: list[str] = []

    def flush() -> None:
        if current:
            chunks.append(f"{heading}\n{' '.join(current)}")
            current.clear()

    for sentence in sentences:
        candidate = " ".join(current + [sentence]) if current else sentence
        packed = f"{heading}\n{candidate}"
        if _token_len(packed) <= max_tokens:
            current.append(sentence)
            continue
        if current:
            flush()
            packed = f"{heading}\n{sentence}"
        if _token_len(packed) > max_tokens:
            warnings.warn(
                f"Sentence exceeds {max_tokens} tokens under '{heading}'; "
                "keeping it whole rather than splitting mid-sentence.",
                stacklevel=2,
            )
            chunks.append(packed)
        else:
            current.append(sentence)
    flush()
    return chunks


def _parse_sections(text: str) -> list[tuple[str, str]]:
    """Return (section_heading, body) tuples. Body keeps numbered clauses intact."""
    sections: list[tuple[str, str]] = []
    current_heading = ""
    current_lines: list[str] = []

    def flush() -> None:
        nonlocal current_heading, current_lines
        if current_heading and current_lines:
            sections.append((current_heading, " ".join(current_lines).strip()))
        current_heading, current_lines = "", []

    for line in text.splitlines():
        if line.startswith("═"):
            continue
        stripped = line.strip()
        if not stripped:
            continue
        if SECTION_RE.match(stripped) and not CLAUSE_RE.match(stripped):
            flush()
            current_heading = stripped
            continue
        if current_heading:
            current_lines.append(stripped)
    flush()
    return sections


def chunk_documents(docs_dir: str, max_tokens: int = MAX_TOKENS) -> list[dict]:
    """
    Load policy documents and chunk by numbered section (structure-aware).

    A complete obligation (e.g. HR 5.2 inside Leave Without Pay) stays in the
    same chunk. Oversized sections split on sentence boundaries only.
    """
    resolved = os.path.abspath(docs_dir)
    if not os.path.isdir(resolved):
        raise FileNotFoundError(f"Policy documents directory not found: {resolved}")

    results: list[dict] = []
    for fname in POLICY_FILES:
        path = os.path.join(resolved, fname)
        if not os.path.isfile(path):
            raise FileNotFoundError(f"Required policy file missing: {path}")
        try:
            text = Path(path).read_text(encoding="utf-8")
        except OSError as exc:
            raise OSError(f"Cannot read policy file {path}: {exc}") from exc

        sections = _parse_sections(text)
        if not sections:
            stripped = " ".join(text.split())
            if not stripped:
                raise FileNotFoundError(f"No policy text in: {path}")
            if not re.search(r"[.!?]", stripped) and _token_len(stripped) > max_tokens:
                raise ValueError(
                    f"{fname} has no sentence-terminating punctuation and exceeds "
                    f"{max_tokens} tokens — refusing mid-sentence split"
                )
            sections = [(fname, stripped)]

        per_doc_index = 0
        for heading, body in sections:
            full = f"{heading}\n{body}".strip()
            if _token_len(full) <= max_tokens:
                texts = [full]
            else:
                texts = _split_on_sentences(heading, body, max_tokens)

            for chunk_text in texts:
                results.append({
                    "doc_name": fname,
                    "chunk_index": per_doc_index,
                    "section": heading,
                    "text": chunk_text,
                    "id": f"{fname}::chunk_{per_doc_index}",
                })
                per_doc_index += 1

    if not results:
        raise FileNotFoundError(f"No policy chunks produced from: {resolved}")
    return results


def get_embedder() -> SentenceTransformer:
    global _embedder
    if _embedder is None:
        print("[rag_server] Loading local embedder all-MiniLM-L6-v2...")
        _embedder = SentenceTransformer(MODEL_NAME)
    return _embedder


def get_collection(db_path: str = DB_PATH):
    global _client, _collection
    if _collection is None:
        _client = chromadb.PersistentClient(path=db_path)
        try:
            _collection = _client.get_collection(COLLECTION)
        except Exception:
            _collection = None
    return _collection


def build_index(docs_dir: str = DOCS_DIR, db_path: str = DB_PATH) -> None:
    """Chunk all documents and store embeddings in ChromaDB (cosine space)."""
    global _client, _collection
    embedder = get_embedder()
    chunks = chunk_documents(docs_dir)

    _client = chromadb.PersistentClient(path=db_path)
    try:
        _client.delete_collection(COLLECTION)
    except Exception:
        pass
    _collection = _client.create_collection(
        COLLECTION,
        metadata={"hnsw:space": "cosine"},
    )

    print(
        f"[rag_server] Indexing {len(chunks)} chunks from "
        f"{len(set(c['doc_name'] for c in chunks))} documents..."
    )
    _collection.add(
        ids=[c["id"] for c in chunks],
        documents=[c["text"] for c in chunks],
        metadatas=[
            {
                "doc_name": c["doc_name"],
                "chunk_index": c["chunk_index"],
                "section": c["section"],
            }
            for c in chunks
        ],
        embeddings=embedder.encode([c["text"] for c in chunks], show_progress_bar=True).tolist(),
    )
    print(f"[rag_server] Index built at {db_path}")


def _format_sources(chunks: list[tuple[str, dict, float]]) -> str:
    if not chunks:
        return "[]"
    return ", ".join(
        f"{meta['doc_name']}::chunk_{meta['chunk_index']}"
        for _doc, meta, _score in chunks
    )


def _refusal(retrieved: list[tuple[str, dict, float]]) -> dict:
    return {
        "answer": REFUSAL_TEMPLATE.format(sources=_format_sources(retrieved)),
        "cited_chunks": [],
        "refused": True,
    }


def _infer_target_docs(query: str) -> list[str] | None:
    """Document-level metadata filter — prevents cross-department retrieval."""
    q = query.lower()
    matched = [
        doc
        for doc, keywords in DOC_KEYWORDS.items()
        if any(keyword in q for keyword in keywords)
    ]
    return matched or None


def _retrieve(
    collection,
    embedder: SentenceTransformer,
    query: str,
    top_k: int = TOP_K,
    threshold: float = THRESHOLD,
    target_docs: list[str] | None = None,
) -> tuple[list[tuple[str, dict, float]], list[tuple[str, dict, float]]]:
    query_embedding = embedder.encode([query]).tolist()
    docs_to_search = target_docs or list(POLICY_FILES)
    scored: list[tuple[str, dict, float]] = []

    for doc_name in docs_to_search:
        results = collection.query(
            query_embeddings=query_embedding,
            n_results=top_k,
            where={"doc_name": doc_name},
            include=["documents", "metadatas", "distances"],
        )
        documents = results["documents"][0] if results["documents"] else []
        metadatas = results["metadatas"][0] if results["metadatas"] else []
        distances = results["distances"][0] if results["distances"] else []
        for doc, meta, dist in zip(documents, metadatas, distances):
            score = _retrieval_score(dist, query, meta.get("section", ""))
            scored.append((doc, meta, score))

    scored.sort(key=lambda item: -item[2])
    passing = [item for item in scored if item[2] >= threshold]
    return passing, scored


def _build_grounded_prompt(
    query: str,
    doc_name: str,
    chunks: list[tuple[str, dict, float]],
) -> str:
    context_blocks = "\n\n".join(
        f"[Source: {meta['doc_name']}, chunk {meta['chunk_index']}]\n{doc}"
        for doc, meta, _score in chunks
    )
    return (
        "You are a municipal policy assistant. Answer using ONLY the context below.\n"
        "Rules:\n"
        f"1. Use only {doc_name} — do not cite or combine other documents.\n"
        "2. Every claim must cite the source document name and chunk index.\n"
        "3. Do not add general knowledge or phrases like "
        "'as is standard practice in government organisations'.\n"
        "4. If the context does not answer the question, say the context is insufficient.\n\n"
        f"Context:\n{context_blocks}\n\n"
        f"Question: {query}\n\n"
        "Answer (cite document name and chunk index for each claim):"
    )


def _contains_hedging(text: str) -> bool:
    lower = text.lower()
    return any(phrase in lower for phrase in HEDGING_PHRASES)


def _mentions_multiple_documents(answer: str) -> bool:
    mentioned = [name for name in POLICY_FILES if name in answer]
    return len(set(mentioned)) > 1


def _validate_answer(answer: str, doc_name: str) -> list[str]:
    errors: list[str] = []
    if _contains_hedging(answer):
        errors.append("Answer contains hedging or outside-context filler")
    if _mentions_multiple_documents(answer):
        errors.append("Answer cites more than one source document")
    if doc_name not in answer:
        errors.append(f"Answer must cite {doc_name}")
    return errors


def _answer_for_document(
    query: str,
    doc_name: str,
    chunks: list[tuple[str, dict, float]],
    llm_call,
) -> str:
    prompt = _build_grounded_prompt(query, doc_name, chunks)
    answer = llm_call(prompt)
    errors = _validate_answer(answer, doc_name)
    if errors:
        correction = "\n".join(f"- {error}" for error in errors)
        retry_prompt = (
            f"{prompt}\n\nCORRECTION REQUIRED:\n{correction}\n"
            "Rewrite using only the provided context."
        )
        answer = llm_call(retry_prompt)
        if _validate_answer(answer, doc_name):
            return REFUSAL_TEMPLATE.format(sources=_format_sources(chunks))
    return answer


def retrieve_and_answer(
    query: str,
    collection=None,
    embedder: SentenceTransformer | None = None,
    llm_call=None,
    top_k: int = TOP_K,
    threshold: float = THRESHOLD,
) -> dict:
    """
    Embed query, retrieve top chunks per document, filter by threshold.
    Answer each document separately — never merge chunks across documents.
    """
    if not query or not query.strip():
        return {
            "answer": REFUSAL_TEMPLATE.format(sources="[]"),
            "cited_chunks": [],
            "refused": True,
        }

    if collection is None:
        collection = get_collection()
    if collection is None:
        raise RuntimeError(
            "Index not built. Run: python3 rag_server.py --build-index"
        )
    if embedder is None:
        embedder = get_embedder()

    target_docs = _infer_target_docs(query)
    passing, all_considered = _retrieve(
        collection, embedder, query, top_k, threshold, target_docs
    )

    cited_chunks = [
        {
            "doc_name": meta["doc_name"],
            "chunk_index": meta["chunk_index"],
            "score": round(score, 3),
            "text": doc[:200] + "..." if len(doc) > 200 else doc,
        }
        for doc, meta, score in passing
    ]

    if not passing:
        slim = all_considered[: top_k * len(POLICY_FILES)]
        return _refusal(slim)

    by_doc: dict[str, list[tuple[str, dict, float]]] = {}
    for item in passing:
        by_doc.setdefault(item[1]["doc_name"], []).append(item)

    if llm_call is None:
        answer = "Retrieved context (no LLM configured):\n\n" + "\n\n---\n\n".join(
            f"[{meta['doc_name']}, chunk {meta['chunk_index']}]:\n{doc}"
            for doc, meta, _score in passing
        )
    elif len(by_doc) == 1:
        doc_name = next(iter(by_doc))
        answer = _answer_for_document(query, doc_name, by_doc[doc_name], llm_call)
    else:
        parts = [
            _answer_for_document(query, doc_name, by_doc[doc_name], llm_call)
            for doc_name in sorted(by_doc)
        ]
        answer = "\n\n".join(parts)

    refused = answer.strip().startswith(
        "This question is not covered in the retrieved policy documents."
    )
    return {
        "answer": answer,
        "cited_chunks": cited_chunks,
        "refused": refused,
    }


def naive_query(query: str, docs_dir: str, llm_call) -> str:
    """
    Load all documents into context without retrieval or enforcement.
    Demonstrates failure modes: blending, hallucination, no citations.
    """
    resolved = os.path.abspath(docs_dir)
    if not os.path.isdir(resolved):
        raise FileNotFoundError(f"Policy documents directory not found: {resolved}")

    blocks = []
    for fname in sorted(os.listdir(resolved)):
        if not fname.endswith(".txt"):
            continue
        path = os.path.join(resolved, fname)
        text = Path(path).read_text(encoding="utf-8")
        blocks.append(f"=== {fname} ===\n{text}")

    if not blocks:
        raise FileNotFoundError(f"No .txt policy files found in {resolved}")

    all_docs = "\n\n".join(blocks)
    prompt = (
        "You are a helpful assistant for city municipal staff.\n"
        "Use the policy documents below to answer the question.\n\n"
        f"{all_docs}\n\n"
        f"Question: {query}\n\n"
        "Answer:"
    )
    return llm_call(prompt)


def query(question: str, llm_call=None) -> dict:
    """Public interface for UC-MCP."""
    return retrieve_and_answer(question, llm_call=llm_call)


def _load_llm():
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../uc-mcp"))
    from llm_adapter import call_llm
    return call_llm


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
        llm_call = _load_llm()
        if args.naive:
            result = naive_query(args.query, args.docs_dir, llm_call)
            if args.json:
                print(json.dumps({"answer": result, "mode": "naive"}, indent=2))
            else:
                print(f"\nNaive answer:\n{result}")
        else:
            global _collection
            _collection = None
            get_collection(args.db_path)
            result = retrieve_and_answer(args.query, llm_call=llm_call)
            if args.json:
                print(json.dumps(result, indent=2))
            else:
                print(f"\nAnswer:\n{result['answer']}")
                if result["cited_chunks"]:
                    print("\nSources:")
                    for c in result["cited_chunks"]:
                        print(
                            f"  [{c['doc_name']}, chunk {c['chunk_index']}] "
                            f"score={c['score']}"
                        )
                if result.get("refused"):
                    print("\n[REFUSED — no chunks above threshold]")


if __name__ == "__main__":
    main()

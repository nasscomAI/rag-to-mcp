"""
UC-RAG — RAG Server
rag_server.py — Policy Document RAG Server with ChromaDB and Gemini
"""

import os
import re
import sys
import json
import logging
import argparse
from typing import List, Dict, Any, Optional

import chromadb
from sentence_transformers import SentenceTransformer
import google.generativeai as genai

# Setup logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

# Defaults & Configurations
DEFAULT_DOCS_DIR = os.path.join(os.path.dirname(__file__), "../data/policy-documents")
DEFAULT_DB_PATH = os.path.join(os.path.dirname(__file__), "./chroma_db")
COLLECTION_NAME = "policy_docs"
MODEL_NAME = "all-MiniLM-L6-v2"
MAX_TOKENS = 400
TOP_K = 3
SIMILARITY_THRESHOLD = 0.6  # Standard similarity threshold per README rules (0.6)

REFUSAL_TEMPLATE = (
    "This question is not covered in the retrieved policy documents. "
    "Retrieved chunks: {sources}. "
    "Please contact the relevant department for guidance."
)

# ... (keep other parts unchanged)


# Global cached instances
_embedder: Optional[SentenceTransformer] = None
_client: Optional[chromadb.PersistentClient] = None
_collection = None

def get_embedder() -> SentenceTransformer:
    """Lazy load sentence-transformer embedder."""
    global _embedder
    if _embedder is None:
        logging.info(f"Loading SentenceTransformer model '{MODEL_NAME}'...")
        _embedder = SentenceTransformer(MODEL_NAME)
    return _embedder

def get_collection(db_path: str = DEFAULT_DB_PATH):
    """Retrieve ChromaDB collection, returning None if not yet created."""
    global _client, _collection
    if _collection is None:
        if not os.path.exists(db_path):
            return None
        try:
            _client = chromadb.PersistentClient(path=db_path)
            _collection = _client.get_collection(COLLECTION_NAME)
        except Exception as e:
            logging.debug(f"Chroma collection load error: {e}")
            _collection = None
    return _collection

def call_llm(prompt: str) -> str:
    """Call Gemini Flash API with the prompt string."""
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        return (
            "[GEMINI_API_KEY NOT SET] Set GEMINI_API_KEY environment variable to get LLM response.\n"
            "Retrieved context provided:\n" + prompt
        )
    genai.configure(api_key=api_key)
    last_err = None
    for model_name in ["gemini-3.6-flash", "gemini-2.5-flash", "gemini-3.5-flash"]:
        try:
            model = genai.GenerativeModel(model_name)
            response = model.generate_content(prompt)
            return response.text.strip()
        except Exception as e:
            last_err = e
            if "429" in str(e) or "quota" in str(e).lower():
                continue
            return f"[LLM ERROR] Failed to generate response from Gemini: {e}"
    return f"[LLM ERROR] Failed to generate response from Gemini: {last_err}"

def _split_sentences(text: str) -> List[str]:
    """Split text strictly on sentence boundaries."""
    sentences = re.split(r'(?<=[.!?])\s+', text.strip())
    return [s.strip() for s in sentences if s.strip()]

def _chunk_text(text: str, max_tokens: int = MAX_TOKENS) -> List[str]:
    """
    Accumulate sentences until max_tokens is reached.
    Respects sentence boundaries strictly — never splits mid-sentence.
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

# --- SKILL: chunk_documents ---
def chunk_documents(docs_dir: str = DEFAULT_DOCS_DIR, max_tokens: int = MAX_TOKENS) -> List[Dict[str, Any]]:
    """
    Load all .txt policy files from docs_dir.
    Split each into chunks of max_tokens on sentence boundaries only.
    Return list of: {doc_name, chunk_index, text, id}
    """
    if not os.path.exists(docs_dir):
        logging.error(f"Policy documents directory not found at: {docs_dir}")
        return []

    results = []
    filenames = sorted(os.listdir(docs_dir))

    for fname in filenames:
        if not fname.endswith(".txt"):
            continue
        path = os.path.join(docs_dir, fname)
        try:
            with open(path, mode="r", encoding="utf-8") as f:
                text = f.read()
            chunks = _chunk_text(text, max_tokens=max_tokens)
            for idx, chunk_str in enumerate(chunks):
                results.append({
                    "doc_name": fname,
                    "chunk_index": idx,
                    "text": chunk_str,
                    "id": f"{fname}::chunk_{idx}"
                })
        except Exception as err:
            logging.warning(f"Skipping unreadable document file '{fname}': {err}")

    return results

# --- INDEX BUILDER ---
def build_index(docs_dir: str = DEFAULT_DOCS_DIR, db_path: str = DEFAULT_DB_PATH):
    """
    Chunk all policy documents and store embeddings in ChromaDB.
    Persisted locally at db_path.
    """
    global _client, _collection
    embedder = get_embedder()
    chunks = chunk_documents(docs_dir=docs_dir, max_tokens=MAX_TOKENS)

    if not chunks:
        logging.error("No valid chunks found to build index.")
        return

    _client = chromadb.PersistentClient(path=db_path)
    try:
        _client.delete_collection(COLLECTION_NAME)
    except Exception:
        pass

    _collection = _client.create_collection(COLLECTION_NAME, metadata={"hnsw:space": "cosine"})

    ids = [c["id"] for c in chunks]
    texts = [c["text"] for c in chunks]
    metadatas = [{"doc_name": c["doc_name"], "chunk_index": c["chunk_index"]} for c in chunks]

    logging.info(f"Encoding {len(chunks)} chunks using {MODEL_NAME}...")
    embeddings = embedder.encode(texts, show_progress_bar=False, normalize_embeddings=True).tolist()

    _collection.add(ids=ids, documents=texts, metadatas=metadatas, embeddings=embeddings)
    logging.info(f"Index successfully built and persisted at '{db_path}' ({len(chunks)} chunks indexed).")

# --- SKILL: retrieve_and_answer ---
def retrieve_and_answer(
    query: str,
    db_path: str = DEFAULT_DB_PATH,
    top_k: int = TOP_K,
    threshold: float = SIMILARITY_THRESHOLD,
    llm_func = call_llm
) -> Dict[str, Any]:
    """
    Embed query, retrieve top_k chunks from ChromaDB.
    Filter out chunks below similarity score threshold.
    If 0 chunks pass threshold, return exact refusal template.
    Otherwise call LLM with retrieved context ONLY and return answer + cited chunks.
    """
    collection = get_collection(db_path=db_path)
    if collection is None:
        print("Error: Index has not been built yet. Please run `python rag_server.py --build-index` first.")
        sys.exit(1)

    embedder = get_embedder()
    query_vector = embedder.encode([query], normalize_embeddings=True).tolist()

    raw_results = collection.query(
        query_embeddings=query_vector,
        n_results=top_k,
        include=["documents", "metadatas", "distances"]
    )

    docs = raw_results["documents"][0] if raw_results["documents"] else []
    metadatas = raw_results["metadatas"][0] if raw_results["metadatas"] else []
    distances = raw_results["distances"][0] if raw_results["distances"] else []

    passing_chunks = []
    candidate_sources = []

    # Calculate raw cosine scores
    raw_scores = [round(1.0 - dist, 3) for dist in distances]

    # Batch Min-Max Normalization with relevance floor safeguard
    if raw_scores:
        max_score = max(raw_scores)
        min_score = min(raw_scores)
        if max_score < 0.25:
            # Noise baseline floor safeguard: if top raw similarity is < 0.25, batch is irrelevant
            norm_scores = [round(s / 0.6, 3) for s in raw_scores]
        else:
            diff = max_score - min_score
            if diff < 1e-5:
                norm_scores = [1.0 for _ in raw_scores]
            else:
                norm_scores = [round((s - min_score) / diff, 3) for s in raw_scores]
    else:
        norm_scores = []

    for doc, meta, dist, norm_score in zip(docs, metadatas, distances, norm_scores):
        source_id = f"{meta['doc_name']}::chunk_{meta['chunk_index']}"
        candidate_sources.append(source_id)

        if norm_score >= threshold:
            passing_chunks.append({
                "doc_name": meta["doc_name"],
                "chunk_index": meta["chunk_index"],
                "score": norm_score,
                "text": doc,
                "source_id": source_id
            })

    # If zero chunks pass similarity threshold -> Output Refusal Template
    if not passing_chunks:
        sources_str = ", ".join(candidate_sources) if candidate_sources else "none"
        refusal_msg = REFUSAL_TEMPLATE.format(sources=sources_str)
        return {
            "answer": refusal_msg,
            "cited_chunks": [],
            "refused": True
        }

    # Group passing chunks by document to prevent cross-document blending
    docs_map: Dict[str, List[Dict[str, Any]]] = {}
    for chunk in passing_chunks:
        doc_name = chunk["doc_name"]
        if doc_name not in docs_map:
            docs_map[doc_name] = []
        docs_map[doc_name].append(chunk)

    formatted_context_blocks = []
    for doc_name, doc_chunks in docs_map.items():
        block_text = f"=== DOCUMENT: {doc_name} ===\n"
        for c in doc_chunks:
            block_text += f"[Source: {c['doc_name']}, Chunk: {c['chunk_index']}]\n{c['text']}\n"
        formatted_context_blocks.append(block_text)

    context_str = "\n\n".join(formatted_context_blocks)

    grounded_prompt = f"""You are a strict, grounded Policy Assistant for City Operations.
Answer the user's question using ONLY the provided retrieved context below.

STRICT RULES:
1. Use ONLY facts explicitly mentioned in the context. Do NOT use outside knowledge, general assumptions, or ungrounded assertions.
2. For EVERY claim made in your answer, you MUST explicitly cite the source document name and chunk index (e.g., [policy_hr_leave.txt, chunk 0]).
3. If context contains chunks from different documents, present the facts for EACH document separately. NEVER merge or blend content from different policy documents into one single claim.
4. If the provided context does NOT contain enough information to answer the question, state explicitly: "This question is not covered in the retrieved policy documents."

Retrieved Context:
{context_str}

User Question: {query}

Grounded Answer:"""

    answer_text = llm_func(grounded_prompt)

    cited_chunks = [
        {
            "doc_name": c["doc_name"],
            "chunk_index": c["chunk_index"],
            "score": c["score"]
        }
        for c in passing_chunks
    ]

    return {
        "answer": answer_text,
        "cited_chunks": cited_chunks,
        "refused": False
    }

# --- NAIVE MODE (demonstrates failure modes) ---
def naive_query(query: str, docs_dir: str = DEFAULT_DOCS_DIR, llm_func = call_llm) -> str:
    """
    Loads all policy documents into context without retrieval or chunking.
    Demonstrates naive prompt failure modes (blending policies, hallucination, no thresholding).
    """
    if not os.path.exists(docs_dir):
        return "Error: Policy documents directory not found."

    all_docs = []
    for fname in sorted(os.listdir(docs_dir)):
        if fname.endswith(".txt"):
            path = os.path.join(docs_dir, fname)
            with open(path, mode="r", encoding="utf-8") as f:
                all_docs.append(f"--- Document: {fname} ---\n{f.read()}")

    full_context = "\n\n".join(all_docs)

    naive_prompt = f"""Answer the user question based on these policy documents:

{full_context}

Question: {query}
Answer:"""

    return llm_func(naive_prompt)

def query_public(question: str, llm_call=None) -> Dict[str, Any]:
    """Public function interface for UC-MCP module integration."""
    return retrieve_and_answer(question, llm_func=llm_call or call_llm)

query = query_public

def main():
    if sys.platform == "win32":
        try:
            sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        except Exception:
            pass

    parser = argparse.ArgumentParser(description="UC-RAG RAG Server")
    parser.add_argument("--build-index", action="store_true", help="Build ChromaDB index from policy documents")
    parser.add_argument("--query", type=str, help="Query the RAG server")
    parser.add_argument("--naive", action="store_true", help="Run naive (no retrieval) mode to observe failure modes")
    parser.add_argument("--docs-dir", type=str, default=DEFAULT_DOCS_DIR, help="Path to policy documents directory")
    parser.add_argument("--db-path", type=str, default=DEFAULT_DB_PATH, help="Path to ChromaDB storage directory")
    parser.add_argument("--threshold", type=float, default=SIMILARITY_THRESHOLD, help="Similarity threshold")

    args = parser.parse_args()

    if not args.build_index and not args.query:
        parser.print_help()
        sys.exit(1)

    if args.build_index:
        print("Building ChromaDB index...")
        build_index(docs_dir=args.docs_dir, db_path=args.db_path)
        print("Index build complete.")

    if args.query:
        if args.naive:
            print("\n--- NAIVE QUERY MODE (UNGROUNDED) ---")
            ans = naive_query(args.query, docs_dir=args.docs_dir, llm_func=call_llm)
            print(f"\nNaive Answer:\n{ans}")
        else:
            result = retrieve_and_answer(args.query, db_path=args.db_path, threshold=args.threshold, llm_func=call_llm)
            print(f"\nAnswer:\n{result['answer']}")
            if result.get("cited_chunks"):
                print("\nCited Chunks:")
                for c in result["cited_chunks"]:
                    print(f"  - [{c['doc_name']}, chunk {c['chunk_index']}] (score: {c['score']})")
            if result.get("refused"):
                print("\n[REFUSED — No chunks passed similarity threshold]")

if __name__ == "__main__":
    main()

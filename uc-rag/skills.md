# skills.md — UC-RAG RAG Server

skills:
  - name: chunk_documents
    description: Load all .txt policy documents from a directory and split each into chunks of max 400 tokens, respecting sentence boundaries. Returns chunk metadata for ChromaDB indexing.
    input: path to policy-documents directory (e.g. data/policy-documents/)
    output: list of dicts with keys: doc_name, chunk_index, text, id
    error_handling: If a .txt file is missing or unreadable, log a warning and skip it. Continue chunking remaining files. Never produce a chunk exceeding 400 tokens.

  - name: retrieve_and_answer
    description: Embed a query, retrieve top-k chunks from ChromaDB by cosine similarity, filter by threshold, and call the LLM with retrieved context only. Returns answer plus cited chunks.
    input: query string, ChromaDB collection, SentenceTransformer embedder, llm_call callable
    output: dict with keys: answer (string), cited_chunks (list of {doc_name, chunk_index, score}), refused (bool)
    error_handling: If no chunk scores above similarity threshold 0.6 — return the refusal template with retrieved chunk sources listed. Never generate an answer from general knowledge. If index not built — raise RuntimeError with build instructions.

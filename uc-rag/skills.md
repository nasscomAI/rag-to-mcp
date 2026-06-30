skills:
  - name: chunk_documents
    description: >
      Load all .txt policy files from a directory, split each into sentence-aware
      chunks of maximum 400 tokens, returning a list of chunk dicts with metadata.
    input: >
      Path to a directory containing .txt policy documents.
    output: >
      List of dicts with keys: doc_name (str), chunk_index (int), text (str),
      id (str — unique identifier).
    error_handling: >
      If a file cannot be read, print a warning and skip it. If no files are
      found, return an empty list. Never produce a chunk exceeding max_tokens.

  - name: retrieve_and_answer
    description: >
      Embed a query using sentence-transformers, retrieve top-3 chunks from
      ChromaDB by cosine similarity, filter below 0.6 threshold, call the LLM
      with retrieved context only, return answer + cited chunks.
    input: >
      query (str), collection (ChromaDB collection), embedder (SentenceTransformer
      model), llm_call (callable), top_k (int, default 3), threshold (float, default 0.6).
    output: >
      Dict with keys: answer (str), cited_chunks (list of {doc_name, chunk_index,
      score, text}), refused (bool).
    error_handling: >
      If no chunk scores above the threshold, return the refusal template with
      sources listed. If the index is not built, raise a clear error instructing
      the user to run --build-index first.

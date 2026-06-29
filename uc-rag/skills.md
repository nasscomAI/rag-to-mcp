skills:
  - name: chunk_documents
    description: >
      Load all .txt policy documents from the given directory. Split each
      document into chunks of maximum 400 tokens, respecting sentence
      boundaries so that no chunk splits mid-sentence.
    input: >
      docs_dir: path to directory containing .txt policy documents.
      max_tokens: integer (default 400).
    output: >
      List of dicts: {doc_name, chunk_index, text, id}. Each chunk's text
      is a contiguous block of complete sentences not exceeding max_tokens.
    error_handling: >
      If a file is missing or unreadable, log a warning to stderr and
      skip that file. Processing continues for remaining files.

  - name: retrieve_and_answer
    description: >
      Embed the query using sentence-transformers, retrieve the top 3
      most similar chunks from ChromaDB, filter out chunks scoring below
      the 0.6 similarity threshold, build a prompt using ONLY the passing
      chunks as context, call the LLM, and return the answer with cited
      chunk metadata.
    input: >
      query: string. collection: ChromaDB collection. embedder:
      SentenceTransformer model. llm_call: callable(str) -> str.
      top_k: int (default 3). threshold: float (default 0.6).
    output: >
      Dict with keys: answer (string), cited_chunks (list of
      {doc_name, chunk_index, score, text}), refused (bool).
    error_handling: >
      If no chunk passes the 0.6 similarity threshold, return the refusal
      template with isError: true. Never generate an answer from general
      knowledge.

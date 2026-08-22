# skills.md — UC-RAG RAG Server
skills:
  - name: chunk_documents
    description: >
      Load every .txt policy document from the policy-documents directory and
      split each into sentence-aware chunks of at most 400 tokens. Never splits
      a chunk in the middle of a sentence.
    input: path to the policy-documents directory
    output: >
      list of chunk dicts: {doc_name, chunk_index, text, id}
    error_handling: >
      Skip files that are not .txt. If a document is missing or unreadable,
      log/raise and continue with the remaining documents. An empty directory
      yields an empty list (build_index should then fail loudly rather than
      build an empty collection).

  - name: retrieve_and_answer
    description: >
      Embed the query with sentence-transformers, retrieve the top-3 chunks from
      ChromaDB (cosine space) by similarity, filter out chunks scoring below 0.6,
      then answer from the retrieved context only. If the passing chunks span
      more than one document, answer each document separately and never blend
      them. Return the answer plus citations; refuse when nothing is relevant.
    input: query string
    output: >
      {answer: str, cited_chunks: [{doc_name, chunk_index, score, text}],
       refused: bool}
    error_handling: >
      If the index has not been built, raise a RuntimeError pointing to
      --build-index. If no chunk meets the similarity threshold, return the
      refusal template (refused=true) with no LLM answer. If the LLM call
      errors, return the error string and the retrieved context rather than
      falling back to general knowledge.

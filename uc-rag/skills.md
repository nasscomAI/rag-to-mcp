# skills.md — UC-RAG RAG Server

skills:
  - name: chunk_documents
    description: >
      Loads every .txt file from data/policy-documents/, splits each into
      sentence-aware chunks capped at 400 tokens, and tags each chunk with
      its source document name and index within that document.
    input: >
      docs_dir (str) — path to the policy-documents directory.
    output: >
      list[dict] — one entry per chunk: {doc_name, chunk_index, text, id}.
      No chunk exceeds 400 tokens; no chunk ends mid-sentence.
    error_handling: >
      A missing docs_dir raises FileNotFoundError with the attempted path
      (fails loudly at index-build time rather than silently indexing zero
      documents). A file that isn't valid UTF-8 text is skipped with a
      logged warning naming the file; the remaining documents still index.

  - name: retrieve_and_answer
    description: >
      Embeds the query, retrieves the top-k chunks from ChromaDB by cosine
      similarity, filters out anything below the 0.6 threshold, and calls
      the LLM with only the surviving chunks as context — never the full
      documents.
    input: >
      query (str) — the staff member's policy question.
    output: >
      dict — {answer (str), cited_chunks (list of {doc_name, chunk_index,
      score}), refused (bool)}.
    error_handling: >
      If zero chunks score >= 0.6, retrieve_and_answer does not call the
      LLM at all — it returns the refusal template with refused: True and
      cited_chunks: [] (the rejected candidates are not cited as sources,
      since they didn't pass the relevance bar). If the ChromaDB index has
      not been built yet, it raises a clear RuntimeError instructing the
      caller to run --build-index first, rather than returning an empty or
      fabricated answer.

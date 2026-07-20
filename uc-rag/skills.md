# skills.md — UC-RAG RAG Server

skills:
  - name: chunk_documents
    description: >
      Loads every .txt policy document from data/policy-documents/, splits
      each into sentence-aware chunks capped at 400 tokens, and tags each
      chunk with its source document and index for later citation.
    input: "Path to the policy-documents directory (docs_dir)."
    output: "List of dicts: {doc_name, chunk_index, text, id} — one entry per chunk, in document order."
    error_handling: >
      If docs_dir does not exist or contains no .txt files, raise a clear
      error naming the missing path rather than silently returning an empty
      index. If a single file is unreadable (bad encoding), skip that file
      with a logged warning and continue chunking the remaining documents —
      one bad file must not abort the whole index build.

  - name: retrieve_and_answer
    description: >
      Embeds the query, retrieves the top-3 chunks from ChromaDB by cosine
      similarity, filters out chunks below the 0.6 threshold, and — only if
      at least one chunk passes — calls the LLM with those chunks as the
      sole context to produce a cited answer.
    input: "Query string (question), plus the ChromaDB collection, embedder, and llm_call callable."
    output: "Dict: {answer, cited_chunks: [{doc_name, chunk_index, score}], refused: bool}."
    error_handling: >
      If no retrieved chunk scores above the 0.3 similarity threshold
      (recalibrated from the README's 0.6 — see agents.md enforcement),
      return the refusal template verbatim as `answer`, an empty
      `cited_chunks` list, and `refused: True`
      — never fall through to an ungrounded LLM call. If the ChromaDB
      collection has not been built yet, raise a clear error instructing
      the caller to run --build-index first rather than returning an
      empty/misleading answer.

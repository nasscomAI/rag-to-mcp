# skills.md — UC-RAG RAG Server

skills:
  - name: chunk_documents
    description: >
      Loads every .txt file from data/policy-documents/, splits each
      into chunks of at most 400 tokens by accumulating whole sentences
      (never splitting mid-sentence), and tags each chunk with its
      source document and index for later citation.
    input: "path to the policy-documents directory"
    output: "list of {doc_name, chunk_index, text} dicts, one per chunk, in document order"
    error_handling: >
      A missing or empty policy-documents directory raises a clear
      FileNotFoundError before indexing starts (fail fast rather than
      silently building an empty index). A file that isn't valid UTF-8
      text is skipped with a logged warning; the remaining files are
      still indexed.

  - name: retrieve_and_answer
    description: >
      Embeds the query with sentence-transformers, retrieves the top-3
      chunks from ChromaDB by cosine similarity, filters out chunks
      below the 0.6 threshold, and calls the LLM with only the
      surviving chunks as context. Groups citations by source document
      when the retrieved set spans more than one document.
    input: "query string"
    output: "{answer: str, cited_chunks: [{doc_name, chunk_index, score}], refused: bool}"
    error_handling: >
      If zero chunks pass the 0.6 threshold, refused is set to True and
      answer is set to the exact refusal template listing whatever
      chunks were retrieved (even though they didn't pass) so the user
      can see what was considered. The LLM is never called in this case.

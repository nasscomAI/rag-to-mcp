# skills.md — UC-RAG RAG Server

skills:
  - name: chunk_documents
    description: Load policy .txt files and split them into sentence-aware chunks with metadata.
    input: docs_dir path (defaults to data/policy-documents) and max_tokens (default 400).
    output: >
      A list of {doc_name, chunk_index, text, id} dicts — one per chunk, never
      exceeding max_tokens and never splitting a sentence.
    error_handling: >
      Non-.txt files are skipped. Chunk boundaries respect sentences so a single
      obligation (e.g. HR clause 5.2) is never cut across two chunks.

  - name: retrieve_and_answer
    description: Embed a query, retrieve top-k chunks by cosine similarity, and answer grounded only in them.
    input: query string (plus the ChromaDB collection, embedder, and an llm_call callable).
    output: >
      {answer, cited_chunks: [{doc_name, chunk_index, score, text}], refused}.
      The answer cites sources and is built only from chunks scoring >= 0.6.
    error_handling: >
      If no chunk scores >= 0.6, return the refusal template with the inspected
      sources and refused=True (no LLM call). The prompt forbids the LLM from using
      outside knowledge or merging chunks from different documents.

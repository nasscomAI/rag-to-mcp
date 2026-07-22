# skills.md — UC-RAG RAG Server

skills:
  - name: chunk_documents
    description: >
      Loads every policy document from data/policy-documents/ and splits
      each into chunks of at most 400 tokens, always breaking on a sentence
      boundary so a single obligation (e.g. HR policy clause 5.2, which
      spans two sentences naming both the Department Head and the HR
      Director as approvers) is never split across two chunks.
    input: >
      Path to the policy-documents directory (data/policy-documents/),
      containing policy_hr_leave.txt, policy_it_acceptable_use.txt, and
      policy_finance_reimbursement.txt.
    output: >
      List of chunk dicts: {doc_name, chunk_index, text}, one entry per
      chunk, in document order, ready to be embedded and upserted into
      ChromaDB with doc_name/chunk_index as metadata.
    error_handling: >
      If the directory is missing or contains no .txt files, raise a clear
      error before building the index — an empty index would silently cause
      every future query to refuse. If a single file is unreadable
      (encoding error, permission error), log the file name and skip only
      that file, continuing to chunk the remaining documents.

  - name: retrieve_and_answer
    description: >
      Embeds the incoming query with sentence-transformers, retrieves the
      top-3 chunks from ChromaDB by similarity, filters out chunks scoring
      below 0.6, and — only if at least one chunk passes — calls the LLM
      with those retrieved chunks as the sole context, instructing it to
      cite document name and chunk index for every claim and to never merge
      chunks from different source documents into one statement.
    input: >
      A natural-language query string, e.g. "Who approves leave without
      pay?"
    output: >
      A dict: {answer: str, cited_chunks: [{doc_name, chunk_index, score}]}.
      When refused, answer is the refusal template and cited_chunks is an
      empty list.
    error_handling: >
      If no chunk scores above the 0.6 similarity threshold, return the
      refusal template verbatim (naming whatever low-scoring chunks were
      retrieved, if any, as "Retrieved chunks: ...") instead of calling the
      LLM at all — this is the primary defense against hallucinated
      answers to out-of-scope questions like "What is the flexible working
      culture?". If the LLM call itself fails (e.g. missing API key),
      surface the retrieved chunks directly rather than crashing, so the
      caller still gets grounded (if unformatted) information.

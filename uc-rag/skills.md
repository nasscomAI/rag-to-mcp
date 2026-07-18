skills:
  - name: chunk_documents
    description: >
      Loads all policy documents from data/policy-documents/,
      splits each document into chunks of maximum 400 tokens on
      sentence boundaries — never mid-sentence — and returns a
      list of chunks with metadata.
    input:
      path: data/policy-documents/
      files:
        - policy_hr_leave.txt
        - policy_it_acceptable_use.txt
        - policy_finance_reimbursement.txt
    output: >
      List of chunk dictionaries, each containing:
      doc_name (source filename), chunk_index (integer position),
      text (chunk content).
    error_handling:
      chunk_boundary_failure: >
        Never use fixed-size chunking. Split on sentence boundaries
        only. If a sentence would cause the chunk to exceed 400
        tokens, start a new chunk at that sentence. Verify that no
        chunk cuts a sentence in half.
      file_missing_or_unreadable: >
        If a policy file is missing or unreadable, log a warning
        with the filename and continue processing remaining files.
        Do not silently skip documents.

  - name: retrieve_and_answer
    description: >
      Takes a query string, embeds it using sentence-transformers,
      retrieves top-3 chunks from ChromaDB by cosine similarity,
      filters out chunks scoring below 0.6, and calls the LLM with
      retrieved chunks as context only. Returns the answer with
      cited chunks.
    input:
      query: string — the staff policy question
    output: >
      answer (string grounded in retrieved chunks) +
      cited_chunks (list of {doc_name, chunk_index, similarity_score}
      for every chunk used in the answer).
    error_handling:
      wrong_chunk_retrieval: >
        Apply metadata filtering on doc_name when the query targets
        a specific policy domain. Do not rely on embedding similarity
        alone. If the query spans two documents, retrieve from each
        document separately and present answers per document — never
        merge chunks from different documents into one answer.
      answer_outside_context: >
        The LLM must use only information present in the retrieved
        chunks. Never add context, qualifiers, or assumptions from
        outside the retrieved set. Every claim in the answer must
        trace back to a specific retrieved chunk.
      no_relevant_chunks: >
        If no retrieved chunk scores above the similarity threshold
        of 0.6, return the refusal template: "This question is not
        covered in the retrieved policy documents. Retrieved chunks:
        [list chunk sources]. Please contact the relevant department
        for guidance." Never generate an answer from general knowledge.

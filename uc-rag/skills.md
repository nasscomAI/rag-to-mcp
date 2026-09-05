skills:
  - name: chunk_documents
    description: >
      Loads all policy documents from data/policy-documents/ and splits each
      into section-level chunks of maximum 400 tokens (tiktoken), keeping
      numbered clauses in the same section together. Prevents chunk boundary
      failure by never splitting mid-sentence so complete obligations
      (e.g. HR clause 5.2 inside Leave Without Pay) stay in one chunk. Returns
      chunks with metadata required for citation and document-level retrieval
      filters.
    input:
      type: directory
      path: data/policy-documents/
      files:
        - policy_hr_leave.txt
        - policy_it_acceptable_use.txt
        - policy_finance_reimbursement.txt
    output:
      type: list
      item:
        doc_name: string — source filename
        chunk_index: integer — 0-based index within that document
        text: string — chunk body, complete sentences only, <= 400 tokens
    error_handling:
      - "chunk boundary failure: never use fixed-size splits that cut mid-sentence; if a sentence would exceed 400 tokens, keep it as one chunk and log a warning rather than splitting the sentence"
      - "if the policy-documents directory is missing or empty: raise FileNotFoundError with the path — do not index an empty corpus"
      - "if a listed policy file is missing or unreadable: raise an error naming the file — do not silently skip and index a partial set"
      - "if a file has no sentence-terminating punctuation: treat the whole file as one chunk if it is <= 400 tokens; otherwise fail with a ValueError rather than mid-sentence splitting"

  - name: retrieve_and_answer
    description: >
      Embeds the query with sentence-transformers, retrieves the top-3 chunks
      from ChromaDB by cosine similarity, drops chunks below 0.6, and calls
      the LLM with surviving chunks as the only context. Prevents wrong-chunk
      retrieval with the 0.6 threshold and document metadata filters. Prevents
      answers outside retrieved context by grounding generation and citing
      doc_name plus chunk_index. Cross-document queries are retrieved per
      document and never merged into one answer.
    input:
      type: string
      field: query
    output:
      type: dict
      fields:
        - answer: string — grounded answer, or the exact refusal template
        - cited_chunks: list of {doc_name, chunk_index, score, text}
    error_handling:
      - "wrong chunk retrieval: after top-3 cosine retrieval, discard every chunk with similarity below 0.6; apply document metadata filters so a query about personal phones does not return HR leave chunks"
      - "if no retrieved chunk scores above 0.6 — return the refusal template exactly and do not call the LLM: 'This question is not covered in the retrieved policy documents. Retrieved chunks: [list chunk sources]. Please contact the relevant department for guidance.'"
      - "answer outside retrieved context: if the LLM adds facts not present in the retrieved chunks, reject and retry once with an explicit retrieved-chunks-only instruction; if still ungrounded, return the refusal template instead of the hallucinated answer"
      - "cross-document merge: if retrieved passing chunks come from more than one document, do not merge them into one answer — retrieve and answer each document separately"
      - "empty or whitespace-only query: return the refusal template with Retrieved chunks: [] — do not invent a policy answer"
      - "index missing or ChromaDB/embedder failure: raise a clear runtime error naming the failure — do not fall back to general-knowledge generation"

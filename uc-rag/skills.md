# skills.md — UC-RAG RAG Server

skills:
  - name: chunk_documents
    description: >
      Load all policy documents from the policy-documents directory and split
      each into chunks of maximum 400 tokens. Splitting respects sentence
      boundaries — a chunk never ends mid-sentence. Each chunk carries
      metadata: doc_name, chunk_index, and text.
    input: >
      Path to the policy-documents directory (e.g. ../data/policy-documents).
      The directory contains .txt files: policy_hr_leave.txt,
      policy_it_acceptable_use.txt, policy_finance_reimbursement.txt.
    output: >
      A list of chunk dicts, each with:
        - doc_name: filename of the source document (e.g. "policy_hr_leave.txt")
        - chunk_index: integer index of the chunk within that document (0-based)
        - text: the chunk text (max 400 tokens, never split mid-sentence)
    error_handling: >
      If a file is missing or unreadable, log the error to stderr and
      continue processing the remaining files. If the directory does not
      exist, raise FileNotFoundError. If a document is empty, skip it.
      Never produce a chunk that exceeds 400 tokens or ends mid-sentence.

  - name: retrieve_and_answer
    description: >
      Take a query string, embed it using sentence-transformers, retrieve
      the top-3 chunks from ChromaDB by cosine similarity, filter out chunks
      scoring below 0.6, and call the LLM with the retrieved chunks as
      context only. The answer must be grounded exclusively in the retrieved
      chunks and must cite document name and chunk index.
    input: >
      A query string (e.g. "Who approves leave without pay?").
      Also requires an initialized ChromaDB collection, a SentenceTransformer
      embedder, and an LLM callable.
    output: >
      A dict with:
        - answer: the generated answer string, grounded in retrieved chunks
        - cited_chunks: list of {doc_name, chunk_index, score} for each chunk
          used in the answer
        - refused: boolean — True if no chunk passed the threshold
    error_handling: >
      If no chunk scores above similarity threshold 0.6, return the refusal
      template with the list of retrieved chunk sources. Do not call the LLM.
      If the ChromaDB collection is empty or the embedder fails, raise a
      RuntimeError with a clear message. Never generate an answer from
      general knowledge when retrieval fails.

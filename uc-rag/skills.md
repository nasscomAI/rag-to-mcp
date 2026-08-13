# skills.md — UC-RAG RAG Server
# Framework: R.I.C.E · CRAFT
# Updated manually after reviewing UC-RAG README and agents.md requirements.
# Two skills defined: chunk_documents and retrieve_and_answer.

skills:
  - name: chunk_documents
    description: >
      Loads policy text documents from `data/policy-documents/` and splits them
      into semantically intact chunks of at most 400 tokens. Chunking splits strictly
      on sentence boundaries to ensure complete clauses (e.g. multi-part approval
      obligations in policy clauses) are never cut mid-sentence across chunk boundaries.
    input:
      type: dict
      fields:
        - dir_path: "str — path to policy documents directory (default: 'data/policy-documents/')"
        - max_tokens: "int — maximum tokens per chunk (default: 400)"
    output:
      type: list[dict]
      fields:
        - doc_name: "str — basename of policy document (e.g., policy_hr_leave.txt)"
        - chunk_index: "int — 0-indexed position of chunk within document"
        - text: "str — chunk text containing complete sentences, max 400 tokens"
    error_handling: >
      If a file is missing or unreadable, log an error to stderr and continue
      processing remaining files. If a sentence exceeds 400 tokens, split on clause
      punctuation while logging a warning. Ensure no zero-length chunks are indexed.

  - name: retrieve_and_answer
    description: >
      Embeds a staff query using sentence-transformers (`all-MiniLM-L6-v2`), retrieves
      top-3 policy chunks from ChromaDB, filters out chunks scoring below 0.6 similarity,
      and generates a grounded answer citing source document names and chunk indices.
      Prevents answer hallucinations, context leakage, and cross-policy blending.
    input:
      type: dict
      fields:
        - query: "str — non-empty staff policy question"
        - top_k: "int — number of chunks to retrieve (default: 3)"
        - similarity_threshold: "float — minimum cosine similarity score (default: 0.6)"
    output:
      type: dict
      fields:
        - answer: "str — grounded answer citing document name and chunk index"
        - cited_chunks: "list[dict] — list of retrieved chunks used in answer [{doc_name, chunk_index, score}]"
        - refused: "bool — True if no chunk met similarity threshold 0.6; False otherwise"
    error_handling: >
      Address all three failure modes:
      1. Chunk boundary failure: Ensure retrieved chunks contain complete sentence clauses.
      2. Wrong retrieval: Use metadata filters if query targets a specific document domain.
      3. Answer outside context: If no retrieved chunk scores above 0.6 similarity threshold,
         return refused: true with the exact refusal template:
         'This question is not covered in the retrieved policy documents. Retrieved chunks: [list chunk sources]. Please contact the relevant department for guidance.'
         Never fall back to LLM general knowledge.

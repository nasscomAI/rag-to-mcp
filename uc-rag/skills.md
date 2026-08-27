skills:
  - name: chunk_documents
    description: >
      Loads all municipal policy text documents from data/policy-documents/, splits each document
      into text chunks of at most 400 tokens strictly along sentence boundaries, and attaches metadata.
    input:
      docs_dir: string (Path to policy documents directory, default: '../data/policy-documents')
      max_tokens: integer (Maximum tokens per chunk, default: 400)
    output:
      type: array
      items:
        doc_name: string
        chunk_index: integer
        text: string
        id: string
    error_handling: >
      If a document file is missing, empty, or unreadable, the error is logged as a warning,
      the problematic file is skipped, and chunking continues for all valid policy files without crashing (preventing chunk boundary failure).

  - name: retrieve_and_answer
    description: >
      Embeds a user query, retrieves top-3 relevant policy chunks from ChromaDB by cosine similarity,
      filters out chunks scoring below 0.6, and calls Gemini to generate a context-grounded answer with source citations.
    input:
      query: string (The user's policy query)
      top_k: integer (Number of candidate chunks to retrieve, default: 3)
      threshold: float (Minimum similarity threshold, default: 0.6)
    output:
      answer: string (Context-grounded answer citing doc_name and chunk_index, or refusal message)
      cited_chunks: array of objects containing doc_name, chunk_index, score, and text
      refused: boolean (True if query failed similarity thresholding)
    error_handling: >
      If no retrieved chunk scores above the 0.6 similarity threshold (or if index is empty/unmatched),
      the skill suppresses general knowledge generation and outputs the exact refusal template:
      'This question is not covered in the retrieved policy documents. Retrieved chunks: {sources}. Please contact the relevant department for guidance.'
      (preventing wrong chunk retrieval and answer outside context failure modes).

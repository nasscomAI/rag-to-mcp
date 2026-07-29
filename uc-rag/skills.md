# skills.md — UC-RAG RAG Server

skills:
  - name: chunk_documents
    description: "Load policy documents from the policy-documents directory, split them into sentence-aware chunks no larger than 400 tokens, and return chunk metadata for retrieval."
    input: "A path to the policy-documents directory containing policy text files."
    output: "A list of chunk dictionaries with doc_name, chunk_index, and text fields."
    error_handling: "If a file is missing or unreadable, skip it, log the issue, and continue with the remaining documents."

  - name: retrieve_and_answer
    description: "Embed a user query, retrieve the top relevant chunks from ChromaDB using cosine similarity, and return a grounded answer with citations."
    input: "A query string entered by the user."
    output: "An answer string plus a list of cited chunks with document names and chunk indexes."
    error_handling: "If no retrieved chunks score above 0.6, return the refusal template instead of answering from general knowledge."

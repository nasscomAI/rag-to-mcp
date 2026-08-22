skills:
  - name: chunk_documents
    description: Ingests raw policy documentation files from local directories, parsing text lines cleanly along strict sentence limits.
    input: File path strings to target configuration documentation.
    output: List of structured dictionaries tracking document names, exact indexes, and text chunks.
    error_handling: Automatically alerts the console logs and halts gracefully if a file resource becomes unreachable.

  - name: retrieve_and_answer
    description: Generates semantic vector weights via sentence-transformers and evaluates cosine match bounds across local document weights.
    input: Raw string query from the user terminal.
    output: A high-fidelity text block string containing strict factual annotations and index citations.
    error_handling: Triggers the absolute verbatim structural fallback refusal block if matching similarity indexes drop beneath 0.6.

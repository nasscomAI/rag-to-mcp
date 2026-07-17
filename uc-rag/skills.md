# skills.md — UC-RAG RAG Server
# INSTRUCTIONS:
# 1. Open your AI tool
# 2. Paste the full contents of uc-rag/README.md
# 3. Use this prompt:
#    "Read this UC README. Generate a skills.md YAML defining the two
#     skills: chunk_documents and retrieve_and_answer. Each skill needs:
#     name, description, input, output, error_handling.
#     error_handling must address the failure modes in the README.
#     Output only valid YAML."
# 4. Paste the output below, replacing this placeholder
# 5. Verify error_handling addresses all three failure modes

skills:
  - name: chunk_documents
    description: Load policy documents and create sentence-aware chunks suitable for embedding and retrieval.
    input: Path to the policy-documents directory and an optional maximum chunk size of 400 tokens.
    output: List of chunk dicts containing doc_name, chunk_index, and text.
    error_handling: Rejects missing document directories, empty document sets, and any individual sentence longer than the configured limit rather than splitting mid-sentence.

  - name: retrieve_and_answer
    description: Embed a question, retrieve the best policy chunks from ChromaDB, and answer from a single grounded source document.
    input: Non-empty query string, ChromaDB collection, embedder, LLM callable, top-k count, and similarity threshold.
    output: Dict containing answer, cited_chunks with document/chunk/score metadata, and refused status.
    error_handling: Returns the refusal template when no chunk scores at least 0.6; rejects empty queries; does not merge chunks from different documents into answer text.

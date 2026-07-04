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
    description: "Split policy documents into sentence-safe chunks of at most 400 tokens."
    input: "Path to the policy documents directory."
    output: "List of chunk dictionaries containing doc_name, chunk_index, and text."
    error_handling: "If a document is missing or unreadable, raise a clear error and stop index building."

  - name: retrieve_and_answer
    description: "Retrieve the top relevant document chunks and answer the query using only those chunks."
    input: "A user policy query string."
    output: "An answer string plus a list of cited chunks with document names and chunk indices."
    error_handling: "If no chunk scores above 0.6, return the refusal template and do not generate an answer from outside the retrieved context."

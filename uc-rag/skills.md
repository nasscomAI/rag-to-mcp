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
    description: Loads all policy documents from data/policy-documents/ and splits each into chunks of at most 400 tokens, splitting only on sentence boundaries so no clause is ever cut mid-sentence.
    input: Path to the policy-documents directory containing the .txt policy files.
    output: List of chunk dicts with doc_name, chunk_index, and text.
    error_handling: Missing or unreadable files raise FileNotFoundError naming the file; chunks are kept within 400 tokens by accumulating whole sentences, so no chunk ever exceeds the limit or splits a clause.

  - name: retrieve_and_answer
    description: Embeds the query with sentence-transformers, retrieves the top-3 chunks from ChromaDB by cosine similarity, filters out chunks below 0.6, groups the remaining chunks by document so chunks from different documents are never merged, and calls the LLM with the retrieved chunks as the only context.
    input: Query string.
    output: Answer string plus the list of cited chunks with doc_name, chunk_index, and score.
    error_handling: If no chunk scores above 0.6, returns the refusal template and no chunks; if the passing chunks span multiple documents, answers from the best-scoring single document only so claims are never blended across policies.

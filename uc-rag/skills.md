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
    description: "Loads every .txt policy document from a directory and splits each into sentence-aware chunks of at most 400 tokens, never cutting a sentence in half, so no obligation spans a chunk boundary."
    input: "path to policy-documents directory (default: data/policy-documents)"
    output: "list of chunk dicts: {doc_name, chunk_index, text, id}, in document then chunk order"
    error_handling: "Non-.txt files are skipped. A directory that doesn't exist or contains no .txt files raises a clear FileNotFoundError/ValueError rather than silently returning an empty index."

  - name: retrieve_and_answer
    description: "Embeds the query, retrieves the top-3 chunks from ChromaDB by cosine similarity, filters out anything below the 0.25 threshold (calibrated empirically — see agents.md), and calls the LLM with only the passing chunks as context — grounding every answer in retrieved text."
    input: "query string"
    output: "dict: {answer: string, cited_chunks: [{doc_name, chunk_index, score}], refused: bool}"
    error_handling: "If zero chunks score >= 0.25, skips the LLM call entirely and returns the refusal template with refused: true and the (non-qualifying) chunk sources listed, so the caller never mistakes a refusal for a real answer."

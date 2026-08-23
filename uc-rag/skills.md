# skills.md — UC-RAG RAG Server

skills:
  - name: chunk_documents
    description: "Loads all .txt policy documents from data/policy-documents/ and splits each into sentence-aware chunks of at most 400 tokens, so no clause is ever cut mid-sentence or split across a chunk boundary."
    input: "docs_dir (str, path to data/policy-documents/), max_tokens (int, default 400)."
    output: "list of dicts: {doc_name, chunk_index, text, id} — one entry per chunk, in document order."
    error_handling: "if docs_dir is missing or contains no .txt files, raises a clear error naming the problem rather than silently returning an empty index; a single unreadable file is skipped with a printed warning so the rest of the corpus still indexes."

  - name: retrieve_and_answer
    description: "Embeds the query, retrieves the top-k chunks from ChromaDB by similarity, filters out anything below the 0.6 threshold, and calls the LLM with only the passing chunks as context — grounding every answer in retrieved text instead of the model's general knowledge."
    input: "query (str), collection (ChromaDB collection), embedder (SentenceTransformer), llm_call (callable), top_k (int, default 3), threshold (float, default 0.6)."
    output: "dict {answer: str, cited_chunks: list of {doc_name, chunk_index, score}, refused: bool}."
    error_handling: "if no chunk clears the similarity threshold, returns the exact refusal template from agents.md with refused=True and does not call the LLM at all — an ungrounded query never reaches generation."

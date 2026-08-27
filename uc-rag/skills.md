skills:
  - name: chunk_documents
    description: "Loads all .txt policy documents from data/policy-documents/ and splits them into sentence-aligned chunks of at most 180 words."
    input: "String path to policy-documents directory"
    output: "List of chunk dictionaries, each containing doc_name, chunk_index, text, and id"
    error_handling: "Raises FileNotFoundError if the input directory is missing or unreadable."

  - name: retrieve_and_answer
    description: "Embeds the query, retrieves the top 3 chunks from ChromaDB using cosine similarity, filters by similarity threshold 0.6, and calls the LLM with retrieved context only."
    input: "String query query"
    output: "A dictionary with answer, cited_chunks list, and refused boolean flag"
    error_handling: "If no chunk has similarity score >= 0.6, returns a refusal template citing the sources that were close."

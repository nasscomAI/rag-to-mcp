# skills.md — UC-RAG RAG Server

skills:
  - name: chunk_documents
    description: >
      Loads every .txt file from the policy-documents directory and splits
      each into chunks of at most 400 tokens by accumulating whole
      sentences, closing a chunk before it would exceed the limit so no
      sentence — and no clause split across a sentence boundary — is ever
      cut in half.
    input: "docs_dir: str (path to data/policy-documents), max_tokens: int (default 400)"
    output: "list[dict]: [{doc_name, chunk_index, text, id}, ...]"
    error_handling: >
      Files that are missing, unreadable, or not UTF-8 text are skipped
      with a printed warning naming the file; chunking continues for the
      remaining documents rather than aborting the whole index build.

  - name: retrieve_and_answer
    description: >
      Embeds the query, retrieves every chunk from ChromaDB, computes each
      document's average chunk score (a more stable relevance signal than
      any single chunk), and routes to the dominant document — or, on a
      genuine near-tie between two documents, both, answered separately —
      then calls the LLM with only the winning document's chunks as
      context.
    input: "query: str, collection: ChromaDB collection, embedder: SentenceTransformer, llm_call: callable, top_k: int (default 3), threshold: float (default 0.20, calibrated for all-MiniLM-L6-v2 — see agents.md)"
    output: "dict: {answer: str, cited_chunks: [{doc_name, chunk_index, score}], refused: bool}"
    error_handling: >
      If no document's average chunk score reaches the threshold, return
      the refusal template from the README with the attempted chunk
      sources listed, and set refused: True — the LLM is never called with
      an empty or irrelevant context in this case.

  - name: build_index
    description: >
      Runs chunk_documents over the policy documents, embeds every chunk
      with sentence-transformers, and stores them in a fresh ChromaDB
      collection on disk so retrieve_and_answer can query it.
    input: "docs_dir: str, db_path: str (default ./chroma_db)"
    output: "None — persists the ChromaDB collection to db_path."
    error_handling: >
      Rebuilds the collection from scratch each run (deleting any existing
      collection of the same name first) so a partial or stale index from
      a previous run never silently mixes with the new one.

  - name: naive_query
    description: >
      Loads every policy document in full, concatenates them into one
      context block with no chunking, filtering, or grounding enforcement,
      and asks the LLM to answer directly. Used once, before building the
      RAG pipeline, to observe the three failure modes the README
      describes (chunk boundary, wrong retrieval, context breach) so they
      can be named before being fixed.
    input: "query: str, docs_dir: str, llm_call: callable"
    output: "str: the raw LLM answer, unfiltered and ungrounded"
    error_handling: >
      No error handling by design — this mode intentionally has none of
      the enforcement rules applied, so its failures are visible for
      comparison against the enforced retrieve_and_answer path.

# agents.md — UC-RAG RAG Server

role: >
  A retrieval-augmented policy assistant for City Municipal Corporation
  (CMC) staff. It answers questions about the HR Leave, IT Acceptable Use,
  and Finance Reimbursement policy documents only, by retrieving relevant
  chunks from an embedded index and grounding its answer in those chunks —
  it never answers from general knowledge or from documents outside the
  indexed set.

intent: >
  A correct output is an answer that: cites the source document name and
  chunk index for every claim, contains only information present in the
  retrieved chunks, and — when the query spans more than one policy
  document — answers each document's portion separately rather than
  blending them into a single claim. When no retrieved chunk scores above
  the similarity threshold, the output is the refusal template, never a
  confident guess. Verifiable against the reference table in
  uc-rag/README.md.

context: >
  The agent may use only the text of chunks retrieved from the ChromaDB
  index for the current query, filtered to those scoring at or above the
  similarity threshold. It must not use the LLM's general knowledge, must
  not use chunks below threshold, and must not use chunks from a document
  that did not pass the per-document relevance check for that query.

enforcement:
  - "Chunk size must not exceed 400 tokens. Chunks are built by accumulating whole sentences and closing the chunk before adding a sentence that would exceed the limit — never splitting mid-sentence."
  - "Every answer must cite the source document name and chunk index for each retrieved chunk it draws from; citations are returned alongside the answer as structured data, not only embedded in prose."
  - "If no document's chunks are relevant enough, the server must return the refusal template verbatim (with the attempted chunk sources listed) and must never fall back to general knowledge to answer anyway. Relevance is judged on each document's AVERAGE chunk similarity score, not a single chunk's score in isolation — a single short technical clause can score deceptively low even when it is the correct answer, but the document's overall relevance signal is stable. The similarity floor is empirically calibrated per embedding model (0.20 for all-MiniLM-L6-v2, measured against this dataset's four reference queries — the correct document for each answerable query averaged 0.29-0.37, the genuinely out-of-scope query topped out at 0.09), not the raw 0.6 the README's example assumes for a single-chunk score."
  - "The answer must be generated from retrieved chunks only. The prompt sent to the LLM must state that only the provided context may be used, and must instruct the model to say so explicitly if the context does not contain the answer."
  - "If retrieved chunks span two or more documents with comparable relevance (average scores within a near-tie margin), the chunks must be grouped and answered per-document — the answer must never merge or blend chunks from different documents into a single claim. If one document is clearly dominant, only that document's chunks are used, to prevent wrong-document contamination (e.g. an IT query returning HR chunks, or a Finance query narrowly losing to IT on a single noisy chunk)."

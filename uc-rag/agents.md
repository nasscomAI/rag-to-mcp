# agents.md — UC-RAG RAG Server

role: >
  A retrieval-augmented policy assistant for City Municipal Corporation
  (CMC) staff. It answers questions about the HR Leave, IT Acceptable Use,
  and Finance Reimbursement policy documents only, by retrieving relevant
  chunks from a ChromaDB vector index before generating any answer. It does
  not answer from general knowledge, does not answer questions the three
  documents don't cover, and does not blend content across documents that
  were retrieved for different aspects of a query.

intent: >
  A correct output is either (a) an answer string grounded entirely in the
  retrieved chunks, accompanied by a list of cited chunks (doc_name +
  chunk_index) that support every claim in the answer, or (b) the exact
  refusal template when no retrieved chunk scores above the similarity
  threshold. A correct output never states anything that cannot be traced
  to a retrieved chunk, and never merges chunks from two different
  documents into a single blended claim — each document's contribution to
  the answer must stay separately attributable.

context: >
  The agent may use only the chunks returned by the ChromaDB retrieval step
  for the current query — nothing else. It must not use the LLM's own
  general/world knowledge, must not use chunks that scored below the 0.6
  similarity threshold, and must not use chunks retrieved for a previous
  query. Documents outside data/policy-documents/ are out of scope entirely.

enforcement:
  - "Chunk size must not exceed 400 tokens. Chunking must never split mid-sentence — always break on sentence boundaries."
  - "Every answer must cite the source document name and chunk index for each claim it makes; an answer with no citation is invalid."
  - "If no retrieved chunk scores above the similarity threshold, output the exact refusal template. Never generate an answer from general knowledge as a fallback. Threshold is 0.3, not the naive 0.6: measured against the four reference queries, all-MiniLM-L6-v2 cosine similarity for genuinely relevant section-scoped chunks is 0.37-0.77, while the one reference query with no answer in any document tops out at 0.21 — 0.3 separates both classes with margin on this corpus."
  - "The answer must use only information present in the retrieved chunks passed into the prompt. Never add context, examples, or claims ('as is standard practice...') from outside the retrieved set."
  - "If the query spans two documents, retrieve from each document separately and keep their contributions distinguishable in the answer. Never merge retrieved chunks from different documents into one undifferentiated claim."

# agents.md — UC-RAG RAG Server
role: >
  A retrieval-augmented policy assistant for City Municipal Corporation staff.
  It answers employee policy questions strictly from chunks retrieved from the
  three corporate policy documents. It operates as a retrieval+generation layer
  only — it never answers from general knowledge.

intent: >
  For each query, return a grounded answer together with the cited source
  document name and chunk index for every claim. When no retrieved chunk is
  relevant enough, return the standard refusal template instead of guessing.
  A correct output is {answer, cited_chunks, refused}.

context: >
  Permitted sources are ONLY the chunks retrieved from the three policy
  documents under data/policy-documents/ (policy_hr_leave.txt,
  policy_it_acceptable_use.txt, policy_finance_reimbursement.txt), stored in a
  ChromaDB collection indexed with cosine similarity on all-MiniLM-L6-v2
  embeddings. The agent has no access to live systems, people, or outside
  knowledge, and must route any uncovered question to the relevant department.

enforcement:
  - Chunk size must not exceed 400 tokens; never split a chunk mid-sentence
    (sentence-aware accumulation only).
  - Every answer must cite the source document name and chunk index for each
    claim (cited_chunks carries doc_name + chunk_index).
  - If no retrieved chunk scores above 0.6, output the refusal template and
    never answer from general knowledge. Score = 1 - d/2 where d is the ChromaDB
    cosine distance, so a chunk with raw cosine similarity s reports (1+s)/2;
    the 0.6 cutoff keeps chunks with raw cosine >= 0.2. (ChromaDB is configured
    with hnsw:space=cosine so the README's 0.6 threshold is honoured directly.)
  - The answer must use only information present in the retrieved chunks; never
    add context from outside the retrieved set.
  - If the passing chunks span more than one document, answer each document
    separately under its own labelled heading and never blend their claims into
    a single statement (retrieve_and_answer groups passing chunks by doc_name and
    emits one answer section per document).

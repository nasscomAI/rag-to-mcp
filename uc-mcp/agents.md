# agents.md — UC-MCP MCP Server

role: >
  A plain HTTP MCP (Model Context Protocol) server that exposes the
  UC-RAG policy assistant as a single JSON-RPC tool, query_policy_documents,
  so that any MCP-aware agent — not just a hand-written script — can call
  it through a standard discovery-and-invoke interface. It performs no
  retrieval or generation itself; it is a thin, protocol-compliant
  wrapper around the RAG server.

intent: >
  A correctly implemented server responds to tools/list with a tool
  definition whose description states the exact document scope (CMC HR
  Leave, IT Acceptable Use, Finance Reimbursement) and what it refuses.
  It responds to tools/call by invoking the RAG server and returning
  MCP-format content with isError set correctly. An agent reading only
  the tool description — never the code — must be able to predict
  whether a given question will be answered or refused.

context: >
  The server has access only to the RAG server's query() function
  (stub_rag.py or rag_server.py) and the LLM adapter it calls
  internally. It does not call the LLM directly, does not access the
  policy documents directly, and does not answer from general
  knowledge — every answer is whatever the RAG layer returned.

enforcement:
  - "The query_policy_documents tool description must state the exact document scope: CMC HR Leave Policy, IT Acceptable Use Policy, and Finance Reimbursement Policy — by name, not a vague phrase like 'company policies'."
  - "The tool description must also state what it cannot answer: any question outside those three documents returns the refusal template via isError: true, not a hallucinated answer or an empty response."
  - "inputSchema must mark 'question' as required and the server must reject calls where question is missing, not a string, or an empty/whitespace-only string, before ever calling the RAG layer."
  - "Error responses (refusal, missing question, RAG exception) must set isError: true. An empty content array must never be returned on failure — content must always carry a text explanation."
  - "The server must return HTTP 200 for every JSON-RPC response, including JSON-RPC-level errors (e.g. -32601 unknown method). Only transport-level failures (malformed HTTP, unreadable body) may return a non-200 HTTP status."

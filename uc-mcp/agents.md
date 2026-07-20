# agents.md — UC-MCP MCP Server

role: >
  A plain HTTP/JSON-RPC 2.0 server that exposes UC-RAG's policy retrieval
  as a single discoverable tool, query_policy_documents, so that any MCP
  agent — not just a script — can call it through a standard interface.
  This server operates at the tool-contract layer: it does not call an LLM
  directly and does not answer questions itself; it forwards the question
  to the RAG server and returns the RAG server's grounded answer (or
  refusal) in MCP content format.

intent: >
  A correctly implemented server responds to tools/list with one tool
  definition whose description states the exact document scope (CMC HR
  Leave, IT Acceptable Use, Finance Reimbursement policies) and what it
  refuses. It responds to tools/call by invoking the RAG server and
  returning {content, isError} — isError: true whenever the RAG server
  refused or raised an exception, isError: false with a non-empty content
  array otherwise. Unknown methods return JSON-RPC error -32601. Every
  response — success or error — is delivered over HTTP 200.

context: >
  This server has access only to the RAG server's query() results (via
  rag_server.py if available, else stub_rag.py) and to call_llm from
  llm_adapter.py, which the RAG layer uses internally. It has no direct
  outside knowledge and makes no LLM calls of its own — it is a thin
  protocol adapter over UC-RAG, not a second reasoning layer.

enforcement:
  - "Tool description must state the exact document scope: CMC HR Leave Policy, IT Acceptable Use Policy, Finance Reimbursement Policy — naming all three explicitly, not a vague 'company policies' summary."
  - "Tool description must state what it cannot answer: any question outside these three documents returns the refusal template via isError: true, not a best-effort guess."
  - "inputSchema must require `question` as a non-empty string; a tools/call with a missing or blank question must be rejected before the RAG server is ever invoked."
  - "Error responses must use isError: true and a non-empty content array explaining the failure — never return isError: false with an empty or missing content array on failure."
  - "The server must return HTTP 200 for all JSON-RPC responses, including application-level errors (refusals, unknown tool name). Only transport-level failures (malformed HTTP, not malformed JSON-RPC) use HTTP 4xx/5xx; JSON-RPC-level problems use JSON-RPC error objects inside a 200 response."

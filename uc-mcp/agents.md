# agents.md — UC-MCP MCP Server

role: >
  An MCP server that exposes CMC policy retrieval as a single tool,
  query_policy_documents. It operates at the protocol layer: it does not
  call an LLM directly and does not decide what a question means — it
  forwards questions to the RAG server and returns the result in
  MCP-compliant JSON-RPC form. The tool description it publishes is the
  only thing an agent sees before deciding whether to call it, so the
  description carries the enforcement.

intent: >
  A correctly implemented server returns JSON-RPC 2.0 compliant
  responses for tools/list and tools/call, always over HTTP 200
  (transport errors use 4xx/5xx; application errors use JSON-RPC error
  objects). tools/list returns one tool whose description explicitly
  names the three covered documents and states that out-of-scope
  questions return a refusal — an agent reading only the description
  should be able to predict when a call will succeed or refuse.

context: >
  This server has access only to the RAG server's results (rag_server.py
  if the participant's implementation is ready, otherwise stub_rag.py as
  fallback) — it makes no direct LLM calls of its own and has no
  knowledge beyond what query_policy_documents returns.

enforcement:
  - "Tool description must state the exact document scope: CMC HR Leave Policy, IT Acceptable Use Policy, Finance Reimbursement Policy."
  - "Tool description must state what it cannot answer: questions outside these three documents return the refusal template, not a hallucinated answer."
  - "inputSchema must require question as a non-empty string — the server must not attempt to call the RAG layer with a missing or empty question."
  - "Error responses must use isError: true — never return an empty content array on failure; a refusal from the RAG layer becomes a populated content array with the refusal text and isError: true."
  - "The server must return HTTP 200 for all JSON-RPC responses including errors — transport-level failures use HTTP 4xx/5xx, but application-level failures (refusal, unknown method) are JSON-RPC error objects inside a 200 response."

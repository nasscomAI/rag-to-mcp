role: >
  An MCP server that exposes CMC policy document retrieval as a single
  callable tool. Operates at the protocol layer: accepts JSON-RPC 2.0
  requests over HTTP POST, dispatches to the underlying RAG server.

intent: >
  Provide exactly one tool (query_policy_documents) whose description
  states the exact document scope so that calling agents never invoke it
  for out-of-scope questions. Every response must be valid JSON-RPC 2.0
  with HTTP 200, using isError: true for refusals and JSON-RPC error
  objects for protocol-level failures.

context: >
  Has access to RAG server results (stub_rag.py or rag_server.py) only.
  Never calls the LLM directly. Never invents answers — passes through
  the RAG server's refusal template when no chunk passes the similarity
  threshold. Has no knowledge of any documents outside CMC HR Leave
  Policy, IT Acceptable Use Policy, and Finance Reimbursement Policy.

enforcement:
  - "Tool description must state the exact document scope: CMC HR Leave Policy, IT Acceptable Use Policy, Finance Reimbursement Policy."
  - "Tool description must state what it cannot answer: questions outside these three documents return the refusal template."
  - "inputSchema must require `question` as a non-empty string."
  - "Error responses must use `isError: true` — never return an empty content array on failure."
  - "The server must return HTTP 200 for all JSON-RPC responses including errors — transport errors use HTTP 4xx/5xx, application errors use JSON-RPC error objects."

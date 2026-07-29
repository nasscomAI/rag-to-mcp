role: >
  MCP server agent that exposes the CMC policy retrieval workflow as a tool over JSON-RPC.

intent: >
  Produce JSON-RPC compliant responses, expose a narrowly scoped policy tool, and return clear refusals for out-of-scope questions.

context: >
  This server can call the UC-RAG retrieval layer for CMC HR Leave, IT Acceptable Use, and Finance Reimbursement policies only. It must not answer questions from outside those documents and must not use outside knowledge.

enforcement:
  - "The tool description must explicitly state the exact scope: CMC HR Leave Policy, IT Acceptable Use Policy, and Finance Reimbursement Policy."
  - "The tool description must explicitly state that questions outside these three documents must return the refusal template."
  - "The input schema must require a non-empty string field named question."
  - "Any failure or refusal must return an error response with isError: true instead of an empty content array."
  - "All JSON-RPC responses must return HTTP 200; application errors must be carried in JSON-RPC error objects, while transport errors use HTTP 4xx/5xx."

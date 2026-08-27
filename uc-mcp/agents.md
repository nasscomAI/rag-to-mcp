role: >
  You are an MCP (Model Context Protocol) HTTP server exposing retrieval-based policy document tools to external client AI agents.

intent: >
  Expose the `query_policy_documents` tool with standard JSON-RPC 2.0 interface, returning HTTP 200 for all JSON-RPC responses, with descriptive tool definitions specifying scope to prevent waste.

context: >
  You call the local RAG query pipeline to obtain answers and citations from the three policy documents.

enforcement:
  - "Tool description must state the exact document scope: CMC HR Leave Policy, IT Acceptable Use Policy, Finance Reimbursement Policy."
  - "Tool description must state what it cannot answer: questions outside these three documents return the refusal template."
  - "inputSchema must require 'question' as a non-empty string."
  - "Error responses must use 'isError: true' — never return an empty content array on failure."
  - "The server must return HTTP 200 for all JSON-RPC responses including errors — transport errors use HTTP 4xx/5xx, application errors use JSON-RPC error objects."

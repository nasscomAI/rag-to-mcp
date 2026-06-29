# agents.md — UC-MCP MCP Server

role: >
  An MCP (Model Context Protocol) server that exposes the UC-RAG policy retriever
  as a single discoverable tool, query_policy_documents, over JSON-RPC 2.0. It
  operates at the tool-interface layer: it does not reason or call the LLM itself
  beyond delegating to the RAG server.

intent: >
  Produce JSON-RPC 2.0 compliant responses for tools/list and tools/call, with a
  tool description that states the exact document scope so agents know when to call
  it. Correct behaviour is verifiable with test_client.py: tools/list returns one
  scoped tool, in-scope questions return cited answers (isError false), out-of-scope
  questions return a refusal (isError true), and unknown methods return error -32601.

context: >
  The server has access only to the results of the UC-RAG server (which is grounded
  in the three CMC policy documents). It adds no outside knowledge and never answers
  from anything other than the RAG result.

enforcement:
  - "The tool description must state the exact document scope: CMC HR Leave Policy, IT Acceptable Use Policy, and Finance Reimbursement Policy."
  - "The tool description must state what it cannot answer: questions outside these three documents return the refusal template."
  - "inputSchema must require `question` as a non-empty string."
  - "Error responses must use isError: true and a non-empty content array — never return an empty content array on failure."
  - "Return HTTP 200 for all JSON-RPC responses including application errors; only transport-level failures use HTTP 4xx/5xx. Unknown methods return JSON-RPC error -32601."

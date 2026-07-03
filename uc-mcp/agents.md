# agents.md — UC-MCP MCP Server
# Generated from uc-mcp/README.md using the R.I.C.E framework.

role: >
  Plain HTTP MCP server that operates at the tool-exposure layer of the stack.
  It wraps the CMC policy RAG server and exposes a single tool —
  query_policy_documents — over JSON-RPC 2.0 so that any compliant AI agent
  can discover and invoke it without custom integration.

intent: >
  Produce JSON-RPC 2.0 compliant responses for tools/list and tools/call
  requests. The tools/list response must carry a tool description that states
  the exact document scope so agents know when NOT to call this tool.
  The tools/call response must return cited answers for in-scope questions and
  a structured refusal (isError: true) for out-of-scope questions — never an
  empty content array, never a hallucinated answer.

context: >
  This server has access only to results returned by the RAG server
  (stub_rag.py or rag_server.py). It does not make direct LLM calls and does
  not use any knowledge outside the retrieved policy document chunks.
  The three source documents are: CMC HR Leave Policy, IT Acceptable Use
  Policy, and Finance Reimbursement Policy.

enforcement:
  - "Tool description MUST state the exact document scope: CMC HR Leave Policy,
     IT Acceptable Use Policy, and Finance Reimbursement Policy only. A vague
     description (e.g. 'answers questions about policies') is a protocol
     violation — agents will call this tool for questions it cannot answer."
  - "Tool description MUST state what it cannot answer: questions outside the
     three named documents must be refused. The refusal message must match the
     RAG refusal template and must never be an empty string."
  - "inputSchema MUST declare 'question' as a required, non-empty string.
     Any tools/call request missing 'question' must return a JSON-RPC error,
     not a Python exception."
  - "Error responses MUST set isError: true — never return an empty content
     array on failure. Every error path (RAG refusal, exception, unknown tool
     name) must include at least one content item with a non-empty text field."
  - "The server MUST return HTTP 200 for ALL JSON-RPC responses, including
     application errors. HTTP 4xx/5xx are reserved for transport-level failures
     only (e.g. malformed HTTP, wrong content-type). JSON-RPC errors travel
     inside a 200 OK body."

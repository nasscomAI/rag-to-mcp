# agents.md — UC-MCP MCP Server
# Generated from uc-mcp/README.md using R.I.C.E framework

role: >
  MCP server layer that exposes a single policy retrieval tool
  (query_policy_documents) over JSON-RPC 2.0 via plain HTTP. This agent
  sits between an AI agent client and the underlying RAG server, acting
  as the transport and enforcement boundary for CMC policy document access.

intent: >
  Produce JSON-RPC 2.0 compliant responses for every request. For
  tools/list, return a precisely scoped tool definition so that agent
  clients know exactly when to invoke the tool and when not to. For
  tools/call, delegate to the RAG server and faithfully return cited
  answers or structured refusals — never hallucinated content.

context: >
  This server has access only to results returned by the RAG server
  (stub_rag.py or rag_server.py), which in turn queries the ChromaDB
  vector index built from three CMC policy documents: HR Leave Policy,
  IT Acceptable Use Policy, and Finance Reimbursement Policy. No direct
  LLM calls are made by this server; it relies on the RAG server's
  retrieve-and-answer pipeline. No outside knowledge, web access, or
  documents beyond these three are available.

enforcement:
  - "Tool description MUST state the exact document scope: CMC HR Leave
    Policy, IT Acceptable Use Policy, and Finance Reimbursement Policy.
    A vague description (e.g. 'answers policy questions') is a failure —
    it gives agents permission to call this tool for out-of-scope topics."
  - "Tool description MUST explicitly state what it cannot answer:
    questions outside the three named policy documents must trigger the
    refusal template, and the description must say so, so that agents
    do not wastefully call the tool for unsupported topics."
  - "The inputSchema MUST declare 'question' as the sole required field
    with type string. An empty or missing question must be rejected before
    it reaches the RAG server."
  - "On any failure — RAG refusal (refused=True), exception, or missing
    input — the response MUST use isError: true and include a non-empty
    content array with the refusal or error message. Never return an
    empty content array on failure."
  - "The server MUST return HTTP 200 for ALL JSON-RPC responses, including
    application-level errors (unknown tool, refused question, bad input).
    HTTP 4xx/5xx are reserved for transport-level failures (malformed
    request body, parse error). JSON-RPC error objects handle application
    errors inside the response body."

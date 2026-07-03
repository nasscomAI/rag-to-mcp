# skills.md — UC-MCP MCP Server
# Generated from uc-mcp/README.md.

skills:
  - name: query_policy_documents
    description: >
      Calls the RAG server with a policy question. Returns a cited answer if
      the question is covered by one or more of the three CMC policy documents
      (HR Leave Policy, IT Acceptable Use Policy, Finance Reimbursement Policy).
      Returns a refusal wrapped as an MCP error response if the RAG server finds
      no chunks above the similarity threshold — meaning the question is outside
      the document scope.
    input: "question (string, required) — the policy question to answer"
    output: >
      MCP content format: {"content": [{"type": "text", "text": "<answer + cited sources>"}],
      "isError": false} on success.
      {"content": [{"type": "text", "text": "<refusal message>"}], "isError": true} on refusal.
    error_handling: >
      If RAG returns refused=True: wrap the RAG refusal message in an MCP
      content response with isError=true. If RAG raises an exception: catch it,
      wrap the exception message in an MCP content response with isError=true.
      Never propagate a Python exception to the HTTP layer — always return a
      structured MCP response.

  - name: serve_mcp
    description: >
      Starts a plain HTTP server that implements JSON-RPC 2.0. Listens on a
      configurable port (default 8765). Accepts POST requests with a JSON-RPC
      body, dispatches to the correct handler, and returns a JSON-RPC compliant
      response. Always returns HTTP 200 for application-level results, including
      JSON-RPC errors.
    input: "HTTP POST request to / with Content-Type: application/json and a JSON-RPC 2.0 body"
    output: >
      HTTP 200 with JSON-RPC 2.0 response body.
      tools/list: {"result": {"tools": [<TOOL_DEFINITION>]}}
      tools/call: {"result": {"content": [...], "isError": bool}}
      Always HTTP 200 — JSON-RPC errors are returned inside the body, not via HTTP status codes.
    error_handling: >
      Unknown method: return JSON-RPC error object with code -32601 (Method not found).
      Malformed JSON body: return JSON-RPC error object with code -32700 (Parse error).
      Missing or wrong tool name in tools/call: return JSON-RPC error with code -32602
      (Invalid params). All error responses still use HTTP 200.

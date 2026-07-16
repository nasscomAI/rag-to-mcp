# skills.md — UC-MCP MCP Server

skills:
  - name: query_policy_documents
    description: Call the RAG server with a policy question and return the result in MCP content format. Handles refusals and errors gracefully.
    input: question string (non-empty)
    output: dict with keys: content (list of {type: "text", text: string}), isError (bool)
    error_handling: If RAG returns refused=True — return isError: true with the refusal message in content. If RAG raises an exception — return isError: true with the error message. Never return an empty content array.

  - name: serve_mcp
    description: Start an HTTP server implementing JSON-RPC 2.0. Dispatches tools/list and tools/call methods. Returns compliant responses for all requests.
    input: HTTP POST with JSON-RPC 2.0 body containing method, params, and id
    output: JSON-RPC 2.0 response with result or error, always HTTP 200
    error handling: Unknown method → JSON-RPC error -32601 Method not found. Malformed JSON → JSON-RPC error -32700 Parse error. Missing/empty question → JSON-RPC error -32602 Invalid params.

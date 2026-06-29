skills:
  - name: query_policy_documents
    description: >
      Call the RAG server with the user's question and return the answer
      in MCP content format. Handles refusals and exceptions by returning
      isError: true with the error message.
    input: >
      question: non-empty string.
    output: >
      Dict with keys: content (list of {type: "text", text: string}),
      isError (bool).
    error_handling: >
      If RAG returns refused=True, return isError: true with the refusal
      message. If RAG raises an exception, return isError: true with the
      exception message.

  - name: serve_mcp
    description: >
      Start an HTTP server that listens for JSON-RPC 2.0 POST requests
      and dispatches them to tools/list or tools/call handlers. Returns
      HTTP 200 for all valid JSON-RPC responses.
    input: >
      HTTP POST with JSON-RPC 2.0 body: {jsonrpc, method, id, params?}.
    output: >
      HTTP 200 with JSON-RPC 2.0 response body.
    error_handling: >
      Unknown method returns JSON-RPC error -32601 Method not found.
      Malformed JSON returns JSON-RPC error -32700 Parse error.

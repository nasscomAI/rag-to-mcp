skills:
  - name: query_policy_documents
    description: "Takes a question, queries the RAG server to get an answer + cited sources, and formats the output into MCP format."
    input: "question string"
    output: "MCP content format containing the text block and isError status"
    error_handling: "If the RAG server returns a refusal or throws an exception, returns a content response with isError set to True."

  - name: serve_mcp
    description: "Starts the ThreadingHTTPServer, listens for JSON-RPC over POST, and dispatches to tools/list and tools/call."
    input: "HTTP POST requests with JSON-RPC body"
    output: "JSON-RPC response payload, always returned with HTTP 200"
    error_handling: "Handles JSON decode errors with code -32700 (Parse error) and unrecognized methods with code -32601 (Method not found)."

# skills.md — UC-MCP MCP Server

skills:
  - name: query_policy_documents
    description: >
      Calls the RAG server (rag_server.py if available, else
      stub_rag.py) with the caller's question and formats the result as
      MCP tool-call content: an answer with citations on success, or an
      isError response on refusal or failure.
    input: "question string (the policy question to answer)"
    output: "{content: [{type: 'text', text: str}], isError: bool}"
    error_handling: >
      Missing/empty/non-string question → isError: true, text explains
      the required input before the RAG layer is ever called. RAG
      returns refused=True (out of scope, or no chunk above threshold)
      → isError: true, text is the RAG layer's refusal template. RAG
      raises an exception (e.g. index not built) → isError: true, text
      is a clear error message, never a stack trace or empty content.

  - name: serve_mcp
    description: >
      Starts a stdlib-only HTTP server on the given port and dispatches
      JSON-RPC 2.0 requests: tools/list returns the tool definition,
      tools/call invokes query_policy_documents, and any other method
      returns a JSON-RPC error.
    input: "HTTP POST to / with a JSON-RPC 2.0 request body"
    output: "JSON-RPC 2.0 response body, always sent with HTTP status 200"
    error_handling: >
      Unknown method → JSON-RPC error -32601 (Method not found). Body
      that isn't valid JSON → JSON-RPC error -32700 (Parse error).
      tools/call for an unknown tool name → JSON-RPC error -32602
      (Invalid params). All of these still return HTTP 200 with the
      JSON-RPC error object in the body.

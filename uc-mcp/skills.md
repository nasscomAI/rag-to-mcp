# skills.md — UC-MCP MCP Server

skills:
  - name: query_policy_documents
    description: >
      Calls the RAG server (rag_server.py, falling back to stub_rag.py)
      with the caller's question and formats the grounded answer or
      refusal as MCP tool-call content.
    input: "question (string) — the policy question to answer, matching TOOL_DEFINITION.inputSchema."
    output: >
      MCP content dict: {"content": [{"type": "text", "text": answer}],
      "isError": bool}. isError is false only when the RAG server returned
      a grounded answer; true for refusals and exceptions.
    error_handling: >
      If the RAG server returns refused=True, return isError: true with
      content text set to the RAG refusal template (never an empty
      content array). If rag_query() raises an exception (e.g. index not
      built), catch it and return isError: true with a content array
      describing the error — never let the exception propagate and crash
      the HTTP handler.

  - name: serve_mcp
    description: >
      HTTP server (MCPHandler.do_POST) that parses a JSON-RPC 2.0 request
      body, dispatches tools/list and tools/call, and always responds with
      HTTP 200 and a JSON-RPC compliant body.
    input: "HTTP POST to / with a JSON-RPC 2.0 request body: {jsonrpc, method, id, params?}."
    output: "JSON-RPC 2.0 response body, always HTTP 200: {jsonrpc, id, result} on success or {jsonrpc, id, error: {code, message}} on failure."
    error_handling: >
      Malformed JSON body → JSON-RPC error -32700 (Parse error). Unknown
      method → JSON-RPC error -32601 (Method not found). Unknown tool name
      inside tools/call → JSON-RPC error -32602 (Invalid params). All of
      these are still delivered over HTTP 200 per the transport-vs-protocol
      error enforcement rule in agents.md.

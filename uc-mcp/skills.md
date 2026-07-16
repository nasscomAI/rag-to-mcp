# skills.md — UC-MCP MCP Server

skills:
  - name: query_policy_documents
    description: >
      Forwards a policy question to the RAG server (rag_server.py, falling
      back to stub_rag.py) and translates its result into MCP content
      format. This is the only tool the server exposes, and the only path
      by which an agent's question reaches the RAG layer.
    input: >
      question (str) — required, non-empty. Requests with a missing or
      blank question are rejected with isError: true before the RAG server
      is called.
    output: >
      dict — {content: [{type: "text", text: <answer or refusal message>}],
      isError: bool}. isError is false only when the RAG layer returned a
      grounded, non-refused answer.
    error_handling: >
      If the RAG server's result has refused: True, return isError: true
      with the refusal template as the content text (never an empty
      content array). If rag_query() raises any exception (index not
      built, LLM adapter failure, etc.), catch it and return isError: true
      with a content message naming the failure — never let the exception
      propagate into a 500 or crash the server process.

  - name: serve_mcp
    description: >
      Starts a stdlib http.server on a configurable port and implements
      JSON-RPC 2.0 dispatch for the two supported methods.
    input: >
      HTTP POST to / with a JSON-RPC 2.0 request body:
      {jsonrpc, method, id, params?}.
    output: >
      JSON-RPC 2.0 response body, always returned with HTTP 200:
      {jsonrpc, id, result} on success or {jsonrpc, id, error} on an
      application-level failure.
    error_handling: >
      Unknown method → JSON-RPC error -32601 "Method not found". Malformed
      JSON body → JSON-RPC error -32700 "Parse error". tools/call for an
      unrecognized tool name → JSON-RPC error -32602 "Invalid params". All
      of these are still delivered over HTTP 200, per the transport-vs-
      application-error rule in agents.md.

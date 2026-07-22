# skills.md — UC-MCP MCP Server

skills:
  - name: query_policy_documents
    description: >
      Executes the query_policy_documents tool: calls the RAG server
      (rag_server.py, falling back to stub_rag.py) with the caller's
      question, and translates the RAG result into MCP content format —
      an answer with cited sources on success, or an explicit refusal on
      out-of-scope/failed queries. Never calls the LLM directly; all
      grounding and refusal logic lives in the RAG layer.
    input: >
      question (string, required, non-empty) — the policy question to
      answer, as provided in tools/call params.arguments.question.
    output: >
      dict {content: [{type: "text", text: str}], isError: bool}. On
      success, text is the RAG-generated answer (optionally suffixed with
      cited chunk sources); isError is false. On refusal or error, text is
      the refusal/error message and isError is true.
    error_handling: >
      If question is missing or empty, return isError: true with a message
      naming the missing field — never call the RAG layer with an empty
      question. If rag_query(...) returns refused: True (no chunk cleared
      the similarity threshold), return isError: true with the RAG
      refusal template as the content text. If the RAG call raises an
      exception (index not built, embedder/LLM failure), catch it and
      return isError: true with a message describing the failure — never
      let an unhandled exception propagate into a raw HTTP 500 with no
      JSON-RPC body.

  - name: serve_mcp
    description: >
      Starts a plain HTTP server (Python stdlib http.server) on a
      configurable port implementing JSON-RPC 2.0 over POST /. Dispatches
      tools/list to return TOOL_DEFINITION and tools/call to execute
      query_policy_documents, returning a spec-compliant JSON-RPC envelope
      for every request.
    input: >
      HTTP POST request to / with a JSON-RPC 2.0 body:
      {"jsonrpc": "2.0", "method": "tools/list" | "tools/call", "id": ...,
      "params": {...}} (params required only for tools/call).
    output: >
      HTTP 200 with a JSON-RPC 2.0 response body: either
      {"jsonrpc": "2.0", "id": ..., "result": {...}} on success/handled
      refusal, or {"jsonrpc": "2.0", "id": ..., "error": {"code": ...,
      "message": ...}} for protocol-level errors.
    error_handling: >
      Unknown method name → JSON-RPC error -32601 "Method not found".
      Malformed/unparseable JSON body → JSON-RPC error -32700 "Parse
      error". tools/call for an unknown tool name → JSON-RPC error -32602
      "Invalid params". All of these still return HTTP 200 with the
      JSON-RPC error object in the body — only genuine transport failures
      (e.g. non-POST method) use an HTTP-level error status.

skills:
  - name: query_policy_documents
    description: >
      Takes a question string, calls the RAG server (stub_rag or
      rag_server) to retrieve relevant policy chunks and generate an
      answer grounded in the retrieved context. Returns MCP content
      format: content array with the answer text + isError boolean.
    input: question (string) — the policy question to answer
    output: >
      dict with keys: content (list of {type: "text", text: str}) and
      isError (bool). If the RAG server refuses (no chunk above
      similarity threshold), returns isError: true with the refusal
      message.
    error_handling: >
      If RAG result has refused=True, return isError: true with the
      refusal message in the content text. If RAG raises an exception,
      return isError: true with the error details. Never return an
      empty content array.

  - name: serve_mcp
    description: >
      Starts a plain HTTP server implementing JSON-RPC 2.0 over POST.
      Dispatches tools/list (return tool definition) and tools/call
      (invoke query_policy_documents). Always returns HTTP 200 for
      JSON-RPC responses.
    input: >
      HTTP POST request with JSON-RPC 2.0 body: method (string),
      params (optional dict), id (number).
    output: >
      JSON-RPC 2.0 response with HTTP 200. For tools/call, wraps
      query_policy_documents result in {result: {content, isError}}.
      For unknown methods, returns JSON-RPC error -32601.
    error_handling: >
      Unknown method → JSON-RPC error -32601 (Method not found).
      Malformed JSON → JSON-RPC error -32700 (Parse error).
      Missing required field → JSON-RPC error -32602 (Invalid params).
      All errors use HTTP 200 with isError: true in the content.

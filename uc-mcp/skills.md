# skills.md — UC-MCP MCP Server

skills:
  - name: query_policy_documents
    description: >
      Call the RAG server with a policy question and return the result in
      MCP content format. On success, returns the answer with cited sources
      and isError: false. On refusal or exception, returns the error
      message with isError: true.
    input: >
      A dict with a 'question' key containing a non-empty string.
      Example: {"question": "Who approves leave without pay?"}
    output: >
      A dict with:
        - content: list of content blocks, each {"type": "text", "text": "..."}
        - isError: boolean — false on success, true on refusal or failure
      On success, the text contains the answer and cited sources.
      On refusal, the text contains the refusal template.
      On exception, the text contains the error message.
    error_handling: >
      If the RAG server returns refused=True, return isError: true with the
      refusal message as the content text. If the RAG server raises an
      exception, return isError: true with the exception message. Never
      return an empty content array on failure — always include an error
      message so the agent knows the call failed and why.

  - name: serve_mcp
    description: >
      Start a plain HTTP server that implements the MCP protocol via
      JSON-RPC 2.0. Handles tools/list (returns the tool definition) and
      tools/call (executes query_policy_documents). All responses —
      including errors — return HTTP 200 with a JSON-RPC 2.0 body.
    input: >
      HTTP POST to / with a JSON-RPC 2.0 body containing:
        - jsonrpc: "2.0"
        - method: "tools/list" or "tools/call"
        - params: (for tools/call) {"name": "query_policy_documents", "arguments": {"question": "..."}}
        - id: request identifier
    output: >
      HTTP 200 with a JSON-RPC 2.0 response body:
        - On success: {"jsonrpc": "2.0", "id": <id>, "result": {...}}
        - On error: {"jsonrpc": "2.0", "id": <id>, "error": {"code": <int>, "message": "<string>"}}
    error_handling: >
      Unknown method → JSON-RPC error -32601 "Method not found".
      Malformed JSON body → JSON-RPC error -32700 "Parse error".
      Missing required params → JSON-RPC error -32602 "Invalid params".
      All errors return HTTP 200 with the error in the JSON-RPC body.

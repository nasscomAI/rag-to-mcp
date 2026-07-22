# skills.md — UC-MCP MCP Server

skills:
  - name: query_policy_documents
    description: >
      Calls the RAG server with the question and formats its result as MCP
      content. Returns the answer as isError: false when the RAG server
      answered; returns the refusal message as isError: true when the RAG
      server refused (out of scope) or raised an exception.
    input: "question: str (non-empty, validated by the JSON-RPC layer before this is called)"
    output: "dict: {content: [{type: 'text', text: str}], isError: bool}"
    error_handling: >
      If the RAG server's result has refused: True, return its refusal
      text with isError: True. If calling the RAG server raises any
      exception (e.g. index not built), catch it and return the error
      message with isError: True — content is never left empty in either
      case.

  - name: serve_mcp
    description: >
      Starts a stdlib-only HTTP server on the configured port and handles
      two JSON-RPC 2.0 methods: tools/list (returns the tool definition)
      and tools/call (validates arguments, invokes query_policy_documents,
      and returns its result).
    input: "HTTP POST to / with a JSON-RPC 2.0 request body"
    output: "JSON-RPC 2.0 response body, always sent with HTTP status 200"
    error_handling: >
      Malformed JSON body -> JSON-RPC error -32700 (Parse error). Unknown
      method -> -32601 (Method not found). tools/call with an unknown tool
      name, or a missing/blank 'question' argument -> -32602 (Invalid
      params), returned before the RAG server is ever called. Any
      unexpected exception during dispatch -> -32603 (Internal error).
      All of the above are still HTTP 200 per the enforcement rule; only a
      genuine transport-level failure would use a non-200 status.

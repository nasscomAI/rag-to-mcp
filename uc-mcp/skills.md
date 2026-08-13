# skills.md — UC-MCP MCP Server
# Framework: R.I.C.E · CRAFT
# Updated manually after reviewing UC-MCP README and agents.md requirements.
# Two skills defined: query_policy_documents and serve_mcp.

skills:
  - name: query_policy_documents
    description: >
      Queries the CMC policy RAG server (HR Leave Policy, IT Acceptable Use
      Policy, and Finance Reimbursement Policy) to answer participant policy
      questions. This tool ONLY answers questions strictly bounded within these
      three CMC policies. Questions outside this scope (e.g., budget forecasts,
      performance reviews, or unlisted policies) will return a refusal response.
    input:
      type: dict
      fields:
        - question: "str — non-empty user query regarding CMC HR, IT, or Finance policy (required)"
    output:
      type: dict
      fields:
        - content: "list[dict] — list containing text object formatted as [{'type': 'text', 'text': 'answer text'}]"
        - isError: "bool — False for grounded policy answers, True for out-of-scope refusals or execution errors"
    error_handling: >
      If the underlying RAG server returns refused=True (out-of-scope query), or
      if an internal exception occurs during retrieval, return content containing
      the refusal or error message and set isError: true. Never return an empty
      content array or set isError: false on a failed query.

  - name: serve_mcp
    description: >
      Starts a plain HTTP server handling Model Context Protocol (MCP) JSON-RPC 2.0
      requests on a configurable port (default 8765). Implements tools/list to
      expose query_policy_documents and tools/call to execute queries against the
      RAG engine.
    input:
      type: dict
      fields:
        - port: "int — port to bind the HTTP server (default: 8765)"
        - request_body: "dict — JSON-RPC 2.0 request with jsonrpc='2.0', method, params, and id"
    output:
      type: dict
      fields:
        - status_code: "int — HTTP status code (always 200 OK for valid JSON-RPC payloads)"
        - body: "dict — JSON-RPC 2.0 response object containing result or error object, matching request id"
    error_handling: >
      Transport errors return HTTP 4xx/5xx. Valid JSON-RPC HTTP requests always
      return HTTP 200 OK containing a JSON-RPC error payload:
      - Unknown method: code -32601 (Method not found)
      - Malformed JSON: code -32700 (Parse error)
      - Invalid params: code -32602 (Invalid params)
      - Internal server exception: code -32603 (Internal error)

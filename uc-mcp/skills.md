skills:
  - name: query_policy_documents
    description: "Queries CMC policy documents (HR Leave, IT Acceptable Use, and Finance Reimbursement policies) and returns grounded answers with cited sources or a formatted refusal."
    input: "question (non-empty string)"
    output: "MCP content format: {'content': [{'type': 'text', 'text': '...'}], 'isError': bool}"
    error_handling: "If RAG returns refused=True, invalid/empty input, or exception occurs: return isError: true with refusal or error message text."

  - name: serve_mcp
    description: "Starts an HTTP POST JSON-RPC 2.0 server on a configurable port (default 8765) to handle tools/list and tools/call requests."
    input: "HTTP POST request with JSON-RPC 2.0 request body"
    output: "JSON-RPC 2.0 compliant response object sent with HTTP status 200 OK"
    error_handling: "Unknown method → JSON-RPC error -32601 Method not found; malformed request → JSON-RPC error -32700 Parse error."

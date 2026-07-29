skills:
  - name: query_policy_documents
    description: "Answer questions only from the CMC HR Leave Policy, IT Acceptable Use Policy, and Finance Reimbursement Policy. Return the refusal template for questions outside those documents."
    input: "A JSON object with a required non-empty string field named question."
    output: "An MCP response object with a content array and an isError flag; successful calls return policy text and citations, while refusals return isError: true."
    error_handling: "If the RAG layer refuses the question or raises an exception, return an error response with isError: true and the refusal or exception message instead of an empty content array."

  - name: serve_mcp
    description: "Start an HTTP-based MCP server on a coWASSXnfigurable port and handle JSON-RPC tools/list and tools/call requests."
    input: "An HTTP POST request containing a JSON-RPC 2.0 body with a method and optional params."
    output: "A JSON-RPC 2.0 response object, always returned with HTTP 200 for application-level responses."
    error_handling: "Unknown methods return JSON-RPC error -32601, malformed requests return -32700, and all application errors are returned in the JSON-RPC response body rather than as empty content."

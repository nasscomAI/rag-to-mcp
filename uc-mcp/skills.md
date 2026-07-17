# skills.md — UC-MCP MCP Server
# INSTRUCTIONS:
# 1. Open your AI tool
# 2. Paste the full contents of uc-mcp/README.md
# 3. Use this prompt:
#    "Read this UC README. Generate a skills.md YAML defining the two
#     skills: query_policy_documents and serve_mcp. Each skill needs:
#     name, description, input, output, error_handling.
#     error_handling must address the failure mode in the README.
#     Output only valid YAML."
# 4. Paste the output below, replacing this placeholder

skills:
  - name: query_policy_documents
    description: Query the RAG server for an answer grounded in the three supported CMC policy documents.
    input: A non-empty question string about the CMC HR Leave, IT Acceptable Use, or Finance Reimbursement policies.
    output: MCP result object containing a non-empty text content array and an isError boolean.
    error_handling: Returns isError true with the RAG refusal message when no policy context supports the question; returns isError true with an explanatory message if retrieval raises an exception.

  - name: serve_mcp
    description: Serve the query_policy_documents tool through JSON-RPC 2.0 over HTTP POST.
    input: HTTP POST request with a JSON-RPC tools/list or tools/call request body.
    output: JSON-RPC 2.0 response; valid JSON-RPC application responses always use HTTP 200.
    error_handling: Returns JSON-RPC -32601 for unknown methods, -32602 for invalid tool parameters, and -32700 for malformed JSON without returning an empty result.

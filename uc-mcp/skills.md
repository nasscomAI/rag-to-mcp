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
    description: "Call the RAG server with the provided question and return the response in MCP content format."
    input: "A non-empty question string about CMC HR, IT, or Finance policies."
    output: "A MCP response object with a content array and isError boolean."
    error_handling: "If RAG refuses or throws an exception, return isError: true and include the refusal or error text."

  - name: serve_mcp
    description: "Start a JSON-RPC 2.0 HTTP service that offers tools/list and tools/call endpoints."
    input: "HTTP POST requests containing a JSON-RPC 2.0 payload."
    output: "JSON-RPC 2.0 response objects, always returned with HTTP 200."
    error_handling: "Unknown method returns JSON-RPC error -32601, parse failures return -32700, and invalid params return -32602."

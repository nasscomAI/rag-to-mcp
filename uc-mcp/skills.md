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
    description: "Calls the RAG server (rag_server.py, falling back to stub_rag.py) with the caller's question and formats the result as MCP content — a real answer when grounded, or an explicit error when refused or scoped incorrectly."
    input: "question string (from tools/call arguments.question)"
    output: "dict: {content: [{type: 'text', text: <answer or refusal message>}], isError: bool}"
    error_handling: "Empty/missing question -> isError: true with a validation message before RAG is even called. RAG refusal (result['refused']) -> isError: true with the refusal template as the content text. Any exception from the RAG layer -> isError: true with the exception message, never an empty content array."

  - name: serve_mcp
    description: "Starts a plain HTTP server (Python stdlib only) on a configurable port and handles JSON-RPC 2.0 requests for tools/list and tools/call."
    input: "HTTP POST to / with a JSON-RPC 2.0 request body: {jsonrpc, method, id, params?}"
    output: "JSON-RPC 2.0 response body, always returned with HTTP status 200"
    error_handling: "Unknown method -> JSON-RPC error -32601. Malformed/non-JSON body -> JSON-RPC error -32700. Unknown tool name in tools/call -> JSON-RPC error -32602 (invalid params). All of these are still delivered over HTTP 200 per the transport-vs-application-error rule in agents.md."

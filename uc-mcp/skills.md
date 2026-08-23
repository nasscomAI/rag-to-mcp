# skills.md — UC-MCP MCP Server

skills:
  - name: query_policy_documents
    description: "Calls the RAG server with the caller's question and formats the result as MCP tool-call content — isError:true with the refusal text if the RAG layer refused or raised, isError:false with the cited answer otherwise."
    input: "question (str) — the policy question to answer."
    output: "dict {content: [{type: 'text', text: str}], isError: bool}."
    error_handling: "if rag_query returns refused=True, returns isError:true with the refusal text as content (never an empty content array); if rag_query raises an exception, returns isError:true with the exception message as content."

  - name: serve_mcp
    description: "Starts the HTTP server on a configurable port and dispatches JSON-RPC 2.0 requests to tools/list and tools/call."
    input: "HTTP POST to / with a JSON-RPC 2.0 request body ({jsonrpc, method, id, params})."
    output: "JSON-RPC 2.0 response body, always returned over HTTP 200."
    error_handling: "unknown method → JSON-RPC error -32601 (Method not found); malformed/non-JSON request body → JSON-RPC error -32700 (Parse error); both still return HTTP 200 with the error object in the body."

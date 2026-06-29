# skills.md — UC-MCP MCP Server

skills:
  - name: query_policy_documents
    description: Call the RAG server for a policy question and format the result as MCP content.
    input: question (string) — a CMC HR / IT / Finance policy question.
    output: >
      MCP content format: {"content": [{"type": "text", "text": ...}], "isError": bool}.
      On success the text carries the grounded answer plus cited sources.
    error_handling: >
      Empty/invalid question, a RAG refusal (no chunk above threshold), or a RAG
      exception all return isError: true with a non-empty explanatory content array.

  - name: serve_mcp
    description: Run a plain-HTTP JSON-RPC 2.0 server exposing the tool on a configurable port.
    input: HTTP POST with a JSON-RPC body (default port 8765).
    output: >
      JSON-RPC 2.0 responses, always HTTP 200. tools/list returns the tool
      definition; tools/call returns the query_policy_documents result.
    error_handling: >
      Unknown method -> JSON-RPC error -32601; unparseable body -> -32700; unknown
      tool name in tools/call -> -32602. All are returned over HTTP 200.

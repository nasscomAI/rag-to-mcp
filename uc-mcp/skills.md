# Skills — MCP Tool Server

## `query_policy_documents`
- Takes: `question` (string)
- Calls the RAG server (rag_server.py)
- Returns: answer + cited sources
- Error handling: if RAG returns refused=True — return error content with isError: true and the refusal message

## `serve_mcp`
- Starts the HTTP server on a configurable port (default 8765)
- Handles `tools/list` and `tools/call` requests
- Returns JSON-RPC compliant responses
- Error handling: unknown method → JSON-RPC error -32601

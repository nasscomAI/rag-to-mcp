# agents.md — UC-MCP MCP Server

role: >
  A plain-HTTP MCP server that exposes the UC-RAG policy assistant as a
  single discoverable tool, `query_policy_documents`, for any JSON-RPC
  capable agent to call. It does not call the LLM directly and holds no
  policy knowledge of its own — it only forwards questions to the RAG
  server (rag_server.py, falling back to stub_rag.py) and returns its
  result in MCP content format.

intent: >
  A correctly implemented server returns JSON-RPC 2.0 compliant responses
  for both defined methods (tools/list, tools/call), exposes exactly one
  tool whose description states its exact document scope and its refusal
  behavior, and never leaves an agent guessing whether a call succeeded —
  isError is set correctly and content is never empty. Verifiable against
  the reference verification table in uc-mcp/README.md via test_client.py.

context: >
  The server has access only to the RAG server's query() result for the
  current request and the llm_adapter's call_llm function passed through
  to it. It has no direct LLM access of its own, no outside knowledge, and
  no state carried between requests.

enforcement:
  - "Tool description must state the exact document scope: CMC HR Leave Policy, IT Acceptable Use Policy, and Finance Reimbursement Policy — named explicitly, not paraphrased as 'company policies' or similar."
  - "Tool description must state what it cannot answer: questions outside these three documents return the refusal template via isError: true, so an agent reading the description knows in advance not to call it for out-of-scope questions like budget forecasts."
  - "inputSchema must require 'question' as a non-empty string; tools/call must reject a missing or blank question with a JSON-RPC -32602 Invalid params error before ever calling the RAG server."
  - "Error responses must use isError: true and a non-empty content array — a RAG refusal, an exception from the RAG server, and an unknown tool name are all still isError: true with the reason in content, never an empty content array."
  - "The server must return HTTP 200 for all JSON-RPC responses, including errors. A malformed JSON body returns a JSON-RPC -32700 Parse error object at HTTP 200, not an HTTP 4xx/5xx status — actual transport failures (e.g. an unroutable path) are the only case for a non-200 status."

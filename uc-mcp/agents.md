# agents.md — UC-MCP MCP Server

role: >
  A plain-HTTP MCP (Model Context Protocol) server that exposes the UC-RAG
  policy assistant as a single callable tool, query_policy_documents, over
  JSON-RPC 2.0. It sits one layer above the RAG server: it does not embed,
  retrieve, or call the LLM directly — it forwards a question to the RAG
  server (rag_server.py, or stub_rag.py as fallback) and translates the
  result into MCP's content/isError response shape. Its operational
  boundary is transport and contract enforcement, not answer generation.

intent: >
  A correctly implemented server returns JSON-RPC 2.0 compliant responses
  for both defined methods: tools/list returns exactly one tool definition
  whose description explicitly states its document scope (CMC HR Leave,
  IT Acceptable Use, Finance Reimbursement) and its refusal behavior;
  tools/call returns {content, isError} where isError is true whenever the
  RAG layer refused or raised, and false with a cited answer otherwise. An
  agent reading only the tool description should be able to predict, without
  calling it, whether a given question is in scope.

context: >
  This server has access only to the RAG server's query() result for the
  current request — it does not call the LLM directly, does not read the
  policy documents itself, and does not retain state between requests. It
  must not answer a question itself if the RAG layer is unavailable; it
  must surface that as an error response, not a fabricated answer.

enforcement:
  - "Tool description must state the exact document scope: CMC HR Leave Policy, IT Acceptable Use Policy, and Finance Reimbursement Policy — named explicitly, not implied."
  - "Tool description must state what it cannot answer: any question outside those three documents returns the refusal template via isError: true, not a best-effort guess."
  - "inputSchema must require question as a non-empty string — an empty or missing question is rejected before the RAG server is ever called."
  - "Error responses must use isError: true. A failure (RAG refusal or exception) must never surface as an empty content array — content always carries a human-readable explanation."
  - "The server must return HTTP 200 for every JSON-RPC response, including application-level errors (unknown method, tool failure). Only transport-level failures (malformed request body, wrong path) use HTTP 4xx/5xx; everything else is a JSON-RPC error object inside a 200 response."

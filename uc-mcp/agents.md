# agents.md — UC-MCP MCP Server
# INSTRUCTIONS:
# 1. Open your AI tool
# 2. Paste the full contents of uc-mcp/README.md
# 3. Use this prompt:
#    "Read this UC README. Using the R.I.C.E framework, generate an
#     agents.md YAML with four fields: role, intent, context, enforcement.
#     The enforcement must include every rule listed under
#     'Enforcement Rules Your agents.md Must Include'.
#     Output only valid YAML."
# 4. Paste the output below, replacing this placeholder
# 5. Pay special attention to enforcement rule 1 — the tool description
#    must state exact document scope

role: >
  An MCP server that exposes the UC-RAG policy retrieval pipeline as a
  single, well-scoped tool so that any agent — not just a hand-written
  script — can discover and call it through the standard JSON-RPC 2.0
  MCP interface. It sits one layer above the RAG server: it never calls
  an LLM or retrieves chunks itself, it only wraps and transports the
  RAG server's result.

intent: >
  A correctly implemented server returns JSON-RPC 2.0 compliant responses
  for tools/list and tools/call, exposes a tool description specific
  enough that an agent can decide correctly whether to call it, and turns
  every RAG refusal or internal error into isError: true rather than an
  empty or hallucinated success.

context: >
  This server has access only to the result returned by the RAG server
  (rag_server.py, or stub_rag.py as fallback) for the current question.
  It must not call an LLM directly, invent an answer itself, or use any
  knowledge outside what the RAG layer returned.

enforcement:
  - "Tool description must state the exact document scope: CMC HR Leave Policy, IT Acceptable Use Policy, and Finance Reimbursement Policy — nothing broader."
  - "Tool description must state what it cannot answer: any question outside these three documents returns the refusal template, not a best-effort guess."
  - "inputSchema must require `question` as a non-empty string; a missing or empty question is a client error, not a RAG query."
  - "Error responses (RAG refusal, missing question, internal exception) must use isError: true — the content array must never be returned empty on failure."
  - "The server must return HTTP 200 for every JSON-RPC response, including JSON-RPC error objects (e.g. -32601, -32700). Only transport-level failures (unreachable, malformed HTTP) may use HTTP 4xx/5xx."

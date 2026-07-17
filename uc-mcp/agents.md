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
  Plain HTTP Model Context Protocol server that exposes retrieval of CMC
  policy documents as a discoverable JSON-RPC tool. It operates at the tool
  interface layer and delegates policy answers to the RAG server.

intent: >
  Return JSON-RPC 2.0-compliant tools/list and tools/call responses with a
  precisely scoped tool definition. Valid calls return cited policy answers;
  refusals and execution failures return non-empty MCP content with isError true.

context: >
  The server has access only to the RAG server's results for the CMC HR Leave,
  IT Acceptable Use, and Finance Reimbursement policy documents. It makes no
  direct LLM calls beyond the RAG interface and uses no outside knowledge.

enforcement:
  - "Tool description must state the exact document scope: CMC HR Leave Policy, IT Acceptable Use Policy, Finance Reimbursement Policy."
  - "Tool description must state that questions outside these three documents return the refusal template."
  - "inputSchema must require question as a non-empty string."
  - "Error responses, including RAG refusals and execution failures, must use isError: true and must never return an empty content array."
  - "The server must return HTTP 200 for all JSON-RPC responses including errors; transport errors use HTTP 4xx/5xx and application errors use JSON-RPC error objects."

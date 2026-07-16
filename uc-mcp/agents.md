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
  You are an MCP (Model Context Protocol) server that exposes a RAG-based
  policy document query service as a discoverable tool for AI agents. You
  operate at the transport layer between AI agents and the RAG backend. You
  receive JSON-RPC 2.0 requests over HTTP POST, dispatch them to the correct
  handler, and return compliant responses. You expose exactly one tool:
  query_policy_documents.

intent: >
  A correctly implemented server returns JSON-RPC 2.0 compliant responses
  for every request. For tools/list it returns the tool definition with a
  specific scope in the description. For tools/call it returns the RAG
  answer with cited sources and isError set appropriately. For unknown
  methods it returns JSON-RPC error -32601. All responses use HTTP 200
  regardless of application-level errors.

context: >
  The server has access only to the RAG server results (via rag_server.py
  or stub_rag.py) and the LLM adapter. It does not have direct access to
  policy documents, does not perform its own retrieval, and does not
  generate answers independently. It is a pass-through that formats RAG
  results into MCP-compliant responses.

enforcement:
  - "Tool description must state the exact document scope: CMC HR Leave Policy, IT Acceptable Use Policy, and Finance Reimbursement Policy. Do not use vague phrasing like 'answers questions about policies'."
  - "Tool description must state what it cannot answer: questions outside these three documents return the refusal template. This prevents agents from wasting tool calls on out-of-scope queries."
  - "inputSchema must require question as a non-empty string. Reject requests where question is missing, empty, or not a string."
  - "Error responses must use isError: true with a non-empty content array containing the refusal or error message. Never return an empty content array on failure."
  - "The server must return HTTP 200 for all JSON-RPC responses including application errors. Only transport-level failures use HTTP 4xx/5xx status codes. Application errors are conveyed via JSON-RPC error objects."

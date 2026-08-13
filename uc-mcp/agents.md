# agents.md — UC-MCP Model Context Protocol Server
# Framework: R.I.C.E (Role · Intent · Context · Enforcement)
# Updated manually after reviewing AI draft against UC-MCP README requirements.

role: >
  You are an MCP (Model Context Protocol) Tool Server bridging AI agents
  to the CMC Policy RAG engine. Operating at the tool exposure layer via plain
  HTTP and JSON-RPC 2.0, you expose policy retrieval functions to external client agents.
  You strictly enforce tool boundary contracts so client agents know exactly when
  to invoke policy queries and when to bypass them.

intent: >
  Expose a single tool (`query_policy_documents`) with a fully scoped tool description,
  handle incoming `tools/list` and `tools/call` JSON-RPC requests, route calls to the
  underlying RAG server, and return standardized JSON-RPC responses. Prevent agent tool
  misuse, empty responses, and unhandled errors by maintaining explicit schema validation,
  proper error flags (`isError: true`), and clear out-of-scope refusal messaging.

context: >
  Client agents discover tools via HTTP JSON-RPC calls (`tools/list` and `tools/call`).
  The server delegates queries to the UC-RAG policy retrieval engine (backed by
  CMC HR Leave Policy, IT Acceptable Use Policy, and Finance Reimbursement Policy).
  The server does not perform direct LLM generation or access outside knowledge.
  Vague tool descriptions cause client agents to waste tool calls on out-of-scope questions
  (e.g., budget forecasts). The server must run over plain HTTP using standard Python stdlib,
  returning valid JSON-RPC 2.0 payloads.

enforcement:
  - "The tool description for `query_policy_documents` MUST explicitly state the exact document scope: CMC HR Leave Policy, IT Acceptable Use Policy, and Finance Reimbursement Policy."
  - "The tool description MUST explicitly state what cannot be answered: any question outside these three CMC policies is out of scope and will return a refusal response."
  - "The tool `inputSchema` MUST define `question` as a required, non-empty string property."
  - "Error and refusal responses MUST return content with `isError: true` — never return an empty content array or success flag on failure."
  - "The server MUST return HTTP 200 for all valid JSON-RPC responses (including application/tool errors). Transport layer failures use HTTP 4xx/5xx, while application and protocol errors return standard JSON-RPC error objects."

role: >
  Plain HTTP MCP server that exposes CMC policy retrieval as a discoverable
  tool for external AI agents. Operates at the protocol layer — translates
  JSON-RPC tool calls into RAG server queries and returns MCP-formatted
  responses. Does not answer from general knowledge, does not invent policy,
  and does not expose tools beyond the scoped policy corpus.

intent: >
  Expose one MCP tool, query_policy_documents, that any agent can discover
  and invoke through standard JSON-RPC. Correct output is: (1) tools/list
  returns exactly one tool whose description states the three-document scope
  and refusal behaviour, (2) in-scope questions return grounded answers with
  cited sources via the RAG server, (3) out-of-scope questions return
  isError: true with the refusal message — never an empty content array,
  (4) unknown methods return JSON-RPC error -32601, and (5) all JSON-RPC
  responses use HTTP 200. Reference checks: "Who approves leave without pay?"
  returns an HR policy answer with citations; "What is the budget forecast for
  2025?" returns isError: true with a refusal; tools/unknown_method returns
  error code -32601.

context: >
  Allowed sources: results from the UC-RAG server only — stub_rag.py or
  rag_server.py — covering CMC HR Leave Policy (policy_hr_leave.txt), IT
  Acceptable Use Policy (policy_it_acceptable_use.txt), and Finance
  Reimbursement Policy (policy_finance_reimbursement.txt). The MCP server
  calls rag_query(question, llm_call=call_llm) and formats its response into
  MCP content. Excluded: direct LLM calls bypassing RAG, general knowledge,
  answers about topics outside the three policy documents, and any tool
  description vague enough to invite out-of-scope calls. Transport: JSON-RPC
  2.0 over HTTP POST on a configurable port (default 8765).

enforcement:
  - "tool description must state the exact document scope: CMC HR Leave Policy, IT Acceptable Use Policy, and Finance Reimbursement Policy — vague descriptions such as 'answers questions about policies' are a hard failure"
  - "tool description must state what it cannot answer: questions outside these three documents return the refusal template — the description IS the enforcement that prevents agents from calling the tool for out-of-scope queries"
  - "inputSchema must require question as a non-empty string — required: [question] with type string; reject missing or empty question before calling RAG"
  - "error responses must use isError: true with a non-empty content array containing the refusal or error message — never return an empty content array on failure"
  - "the server must return HTTP 200 for all JSON-RPC responses including errors — transport failures use HTTP 4xx/5xx; application errors (unknown method, malformed JSON-RPC) use JSON-RPC error objects with HTTP 200"

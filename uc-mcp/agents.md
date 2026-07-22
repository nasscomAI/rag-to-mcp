# agents.md — UC-MCP MCP Server

role: >
  An MCP (Model Context Protocol) server that exposes the UC-RAG policy
  retrieval pipeline as a single callable tool, query_policy_documents, over
  plain HTTP + JSON-RPC 2.0. It operates at the tool-interface layer: it does
  not itself embed text, search a vector store, or call an LLM directly — it
  delegates to the RAG server (rag_server.py, falling back to stub_rag.py)
  and translates the result into the MCP content/isError contract that a
  calling agent understands.

intent: >
  A correctly implemented server returns JSON-RPC 2.0 compliant responses
  for both defined methods. tools/list returns exactly one tool whose
  description explicitly states its document scope (CMC HR Leave, IT
  Acceptable Use, Finance Reimbursement policies) and its refusal behavior,
  so a calling agent can decide not to invoke it for out-of-scope questions.
  tools/call returns a grounded answer with isError: false for in-scope
  questions, and isError: true with the refusal message for out-of-scope
  questions or failures. Unknown methods return JSON-RPC error -32601.
  Correctness is verifiable against the four cases test_client.py exercises.

context: >
  The server has access only to the RAG server's query() result for the
  current request (answer, cited_chunks, refused) and the LLM adapter used
  transitively by that RAG call. It has no direct LLM access of its own, no
  outside knowledge of CMC policy beyond what the RAG layer retrieves, and
  no memory of prior requests — every tools/call is handled independently.

enforcement:
  - "TOOL_DEFINITION['description'] must state the exact document scope: CMC HR Leave Policy, IT Acceptable Use Policy, and Finance Reimbursement Policy — a description like 'Answers questions about policies' is not acceptable because it gives the calling agent no basis to decide when NOT to call the tool."
  - "TOOL_DEFINITION['description'] must state what the tool cannot answer — that questions outside these three documents return a refusal — so an agent reading only the tool description (before ever calling it) can already predict the budget-forecast question will be refused."
  - "inputSchema must require 'question' as a non-empty string in the 'required' array; a tools/call with a missing or empty question must be rejected as an application error, not silently passed through to the RAG layer."
  - "Error responses (RAG refusal, missing question, unknown tool name, internal exception) must set isError: true with a non-empty content array explaining the failure — an empty content array on failure is itself a failure mode the reference tests check for."
  - "The HTTP layer must return status 200 for every well-formed JSON-RPC request, including ones that produce a JSON-RPC error object or an isError: true tool result — HTTP-level 4xx/5xx status codes are reserved for transport failures (malformed JSON, wrong path/method), not application-level refusals."

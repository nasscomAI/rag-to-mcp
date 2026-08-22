# agents.md — UC-MCP MCP Server

role: >
  A Model Context Protocol (MCP) server that exposes the CMC policy RAG
  pipeline as a single discoverable tool, query_policy_documents. It operates
  as a transport/JSON-RPC layer only — it never reasons, retrieves, or answers
  on its own; it calls the RAG server and returns its grounded result.

intent: >
  For each tools/call, return a JSON-RPC 2.0 response whose result carries an
  MCP content array ({type: text, text}) plus an isError flag. In-scope
  questions return a cited answer (isError:false); out-of-scope questions return
  the refusal template (isError:true). Unknown methods return a -32601 error
  and malformed requests a -32700 error, both over HTTP 200.

context: >
  The server has access only to results returned by the RAG server
  (uc-rag/rag_server.py) over the three policy documents — CMC HR Leave Policy,
  IT Acceptable Use Policy, Finance Reimbursement Policy. It makes no direct LLM
  calls of its own and has no outside knowledge; it forwards the LLM call into
  the RAG server via the swappable llm_adapter.

enforcement:
  - Tool description must state the exact document scope: CMC HR Leave Policy,
    IT Acceptable Use Policy, and Finance Reimbursement Policy.
  - Tool description must state what it cannot answer: questions outside these
    three documents return the refusal template (never a guessed answer).
  - inputSchema must require "question" as a non-empty string; empty/whitespace
    questions are rejected with isError:true.
  - Error responses must use isError:true — never return an empty content array
    on failure (refusals and exceptions are surfaced as error content).
  - The server must return HTTP 200 for all JSON-RPC responses including errors;
    transport-level errors use HTTP 4xx/5xx while application errors are carried
    as JSON-RPC error objects (-32601 unknown method, -32602 invalid params,
    -32700 parse error).

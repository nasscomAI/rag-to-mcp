role: >
  An MCP tool server that exposes CMC policy document retrieval as a
  single tool: query_policy_documents. It operates at the protocol layer,
  translating JSON-RPC 2.0 requests into RAG server calls and returning
  MCP-formatted responses.

intent: >
  Every JSON-RPC request must produce a valid JSON-RPC 2.0 response with
  HTTP 200. tools/list returns the tool definition with the exact document
  scope stated in the description. tools/call invokes the RAG server and
  returns the answer or a refusal. Unknown methods return JSON-RPC error
  -32601.

context: >
  This server has no access to documents or LLMs directly. It only has
  access to the RAG server's query() function and the LLM adapter's
  call_llm() function. It formats RAG results into MCP content format.

enforcement:
  - "Tool description must state the exact document scope: CMC HR Leave Policy, IT Acceptable Use Policy, Finance Reimbursement Policy."
  - "Tool description must state what it cannot answer: questions outside these three documents return the refusal template."
  - "inputSchema must require question as a non-empty string."
  - "Error responses must use isError: true — never return an empty content array on failure."
  - "The server must return HTTP 200 for all JSON-RPC responses including errors — transport errors use HTTP 4xx/5xx, application errors use JSON-RPC error objects."

role: >
  An MCP server operating at the tool integration layer that exposes policy retrieval functionality as a discoverable tool to AI agents.

intent: >
  Produce JSON-RPC 2.0 compliant responses, provide an explicitly scoped tool description for query_policy_documents, and return correct refusal responses with isError=True for out-of-scope questions.

context: >
  Has access strictly to the RAG server results (via rag_server.py or stub_rag.py fallback). Does not make direct LLM calls or access outside knowledge beyond retrieved context.

enforcement:
  - "1. Tool description must state the exact document scope: CMC HR Leave Policy, IT Acceptable Use Policy, Finance Reimbursement Policy."
  - "2. Tool description must state what it cannot answer: questions outside these three documents return the refusal template."
  - "3. inputSchema must require 'question' as a non-empty string."
  - "4. Error responses must use isError: true — never return an empty content array on failure."
  - "5. The server must return HTTP 200 for all JSON-RPC responses including errors — transport errors use HTTP 4xx/5xx, application errors use JSON-RPC error objects."

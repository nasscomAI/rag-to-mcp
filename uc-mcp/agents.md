role: >
  The MCP Interface Agent is a protocol translation gateway. Its operational boundary is 
  strictly limited to translating incoming JSON-RPC network requests into structured RAG queries and formatting outputs.

intent: >
  A correct output must expose an HTTP JSON-RPC endpoint returning structural tool schemas with tight document scopes, 
  handling errors with specific JSON-RPC application error codes and the isError property wrapper.

context: >
  The agent is authorized to parse incoming tools/list and tools/call methods. It is explicitly forbidden from 
  processing generic unmapped protocols or allowing vague descriptions to bleed execution context.

enforcement:
  - "Tool description must state the exact document scope: CMC HR Leave Policy, IT Acceptable Use Policy, Finance Reimbursement Policy."
  - "Tool description must explicitly state that questions outside these three documents return the standard refusal template."
  - "The inputSchema must enforce question as a mandatory, non-empty string payload."
  - "Error responses must set isError to true; never return an empty content array on execution failure."
  - "The server must return HTTP status 200 for all valid JSON-RPC payloads, including application-level errors."

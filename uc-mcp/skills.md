skills:
  - name: query_policy_documents
    description: >
      Executes a policy question against the UC-RAG server and returns the
      answer in MCP content format. Prevents vague-tool failure by only being
      callable for questions within the three CMC policy documents. Returns
      grounded answers with cited sources for in-scope queries; returns
      isError: true with the refusal message when RAG sets refused=True.
    input:
      type: object
      fields:
        - question: string — non-empty policy question; required
    output:
      type: dict
      fields:
        - content: list — each item has type (text) and text (answer or refusal message)
        - isError: boolean — false for successful answers, true for refusals and failures
    error_handling:
      - "vague tool scope: tool description in tools/list must name all three documents and state refusal behaviour — agents rely on this to avoid out-of-scope calls"
      - "if RAG returns refused=True (no chunks above threshold or out-of-scope question): return {content: [{type: text, text: refusal_message}], isError: true} — never return an empty content array"
      - "if RAG raises an exception: return {content: [{type: text, text: error description}], isError: true} — do not propagate the exception to the caller"
      - "if question is missing, empty, or whitespace-only: return isError: true with a validation message — do not call RAG"
      - "in-scope success: return {content: [{type: text, text: answer_with_citations}], isError: false}"

  - name: serve_mcp
    description: >
      Starts a plain HTTP MCP server on a configurable port (default 8765) and
      handles JSON-RPC 2.0 requests. Implements tools/list to expose
      query_policy_documents and tools/call to execute it. Prevents protocol
      failures by always returning JSON-RPC-compliant responses with HTTP 200.
    input:
      type: HTTP POST
      body: JSON-RPC 2.0 request
      methods:
        - "tools/list — no params; returns tool definitions"
        - "tools/call — params include name (string) and arguments (object)"
    output:
      type: JSON-RPC 2.0 response
      http_status: 200
      success_fields:
        - "tools/list result — tools array containing TOOL_DEFINITION"
        - "tools/call result — content array and isError boolean"
      error_fields:
        - "error object with code (integer) and message (string)"
    error_handling:
      - "unknown method (e.g. tools/unknown_method): return JSON-RPC error code -32601 Method not found with HTTP 200"
      - "malformed JSON or invalid JSON-RPC body: return JSON-RPC error code -32700 Parse error with HTTP 200"
      - "tools/call with unknown tool name: return JSON-RPC error or isError: true content — never silently succeed"
      - "transport failures only (server not running, connection refused): client receives HTTP 4xx/5xx — application-level errors always use JSON-RPC error objects inside HTTP 200"
      - "never return HTTP 200 with an empty result body — every response must be valid JSON-RPC 2.0"

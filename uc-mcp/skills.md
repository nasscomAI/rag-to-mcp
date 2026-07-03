# skills.md — UC-MCP MCP Server
# Generated from uc-mcp/README.md

skills:
  - name: query_policy_documents
    description: >
      Accepts a natural-language policy question, forwards it to the RAG
      server (stub_rag.py / rag_server.py), and returns the answer with
      cited document sources in MCP content format. Covers ONLY the three
      CMC policy documents: HR Leave Policy, IT Acceptable Use Policy, and
      Finance Reimbursement Policy. Questions outside these documents return
      a refusal with isError: true.
    input: >
      question (string, required) — a non-empty natural-language question
      about CMC HR, IT, or Finance policy.
    output: >
      MCP content object:
        { "content": [{"type": "text", "text": "<answer with citations>"}],
          "isError": false }
      On refusal or error:
        { "content": [{"type": "text", "text": "<refusal or error message>"}],
          "isError": true }
    error_handling: >
      If the RAG server returns refused=True (no chunks above the similarity
      threshold), wrap the refusal message in content array with isError: true.
      If the RAG server raises any exception (index not built, import error,
      runtime failure), catch it, format the exception message as content text,
      and set isError: true. Never return an empty content array on failure.

  - name: serve_mcp
    description: >
      Starts a plain HTTP server that implements JSON-RPC 2.0. Listens on a
      configurable port (default 8765). Accepts HTTP POST requests with a
      JSON-RPC body and dispatches to the appropriate handler:
        - tools/list  → returns the TOOL_DEFINITION for query_policy_documents
        - tools/call  → executes query_policy_documents and returns the result
      All JSON-RPC responses are returned with HTTP 200, including
      application-level errors. Transport errors (bad JSON, wrong method)
      use standard HTTP status codes or JSON-RPC error objects.
    input: >
      HTTP POST to / with Content-Type: application/json body containing a
      valid JSON-RPC 2.0 request object:
        { "jsonrpc": "2.0", "method": "<method>", "id": <int>, "params": {...} }
    output: >
      HTTP 200 with Content-Type: application/json body containing a
      JSON-RPC 2.0 response object. Always HTTP 200 for valid JSON-RPC
      exchanges, even when the application returns an error result.
    error_handling: >
      Unknown method (anything other than tools/list or tools/call):
        return JSON-RPC error object with code -32601 (Method not found).
      Malformed/unparseable JSON body:
        return JSON-RPC error object with code -32700 (Parse error).
      Missing or wrong HTTP method (not POST):
        return HTTP 405 Method Not Allowed.
      All error responses still use HTTP 200 status unless it is a pure
      transport-layer failure.

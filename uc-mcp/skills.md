# skills.md — UC-MCP MCP Server

skills:
  - name: query_policy_documents
    description: >
      Answers employee policy questions grounded only in the CMC HR Leave Policy,
      IT Acceptable Use Policy, and Finance Reimbursement Policy. Returns cited
      answers (source document + chunk). Refuses, with isError=true, any question
      outside those three documents and never answers from outside knowledge.
    input: question (string, non-empty)
    output: >
      {content: [{type: "text", text: str}], isError: bool}
    error_handling: >
      If question is empty/whitespace, return isError:true with a refusal message.
      If the RAG server returns refused=true, return the refusal text with
      isError:true. If the RAG server raises an exception, return the error message
      with isError:true. Never return an empty content array on failure.

  - name: serve_mcp
    description: >
      Starts the plain-HTTP JSON-RPC 2.0 MCP server on a configurable port
      (default 8765) and dispatches requests to the defined tools.
    input: HTTP POST with a JSON-RPC 2.0 body (method, id, params)
    output: >
      JSON-RPC 2.0 response (result or error) returned with HTTP 200 for all
      application-level responses.
    error_handling: >
      Unknown method -> JSON-RPC error -32601. Malformed/non-JSON body -> -32700.
      Unknown tool name in tools/call -> -32602. Transport errors use HTTP 4xx/5xx;
      application errors are always carried as JSON-RPC error objects over HTTP 200.

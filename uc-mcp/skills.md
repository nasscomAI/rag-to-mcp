skills:
  - name: query_policy_documents
    description: Routes tool invocation arguments to the underlying RAG system and structures responses or catches out-of-scope errors.
    input: Dictionary containing a valid 'question' key as a string.
    output: Dict mapping content arrays with structured textual data responses and error state booleans.
    error_handling: Out-of-scope or unmapped queries trigger a refusal content payload paired with an isError true property flag.

  - name: serve_mcp
    description: Spawns an HTTP listener on a specified network port to parse incoming JSON-RPC transport layers.
    input: Port number integer.
    output: Continuously active network protocol socket handling structured requests.
    error_handling: Incoming requests containing an invalid or unmapped RPC method trigger a strict native -32601 protocol error block.

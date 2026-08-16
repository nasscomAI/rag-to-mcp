# R.I.C.E. Prompt — MCP Tool Server

## Role
You are an expert Tool Designer. Your task is to wrap the RAG server into a Model Context Protocol (MCP) tool.

## Instructions
1. Expose a single tool `query_policy_documents`.
2. Provide a strict description stating exactly what documents are covered (CMC HR Leave Policy, IT Acceptable Use Policy, Finance Reimbursement Policy) and what to do if a query falls outside (refuse).
3. Require the `question` argument as a non-empty string.
4. Implement `tools/list` and `tools/call` JSON-RPC methods over HTTP.

## Context
When an AI agent discovers your tool, the tool description is the only enforcement preventing it from calling the tool for out-of-scope questions (like budget forecasts). The description IS the enforcement.

## Enforcement
1. Tool description must state the exact document scope: CMC HR Leave Policy, IT Acceptable Use Policy, Finance Reimbursement Policy.
2. Tool description must state what it cannot answer: questions outside these three documents return the refusal template.
3. inputSchema must require `question` as a non-empty string.
4. Error responses must use `isError: true` — never return an empty content array on failure.
5. The server must return HTTP 200 for all JSON-RPC responses including errors — transport errors use HTTP 4xx/5xx, application errors use JSON-RPC error objects.

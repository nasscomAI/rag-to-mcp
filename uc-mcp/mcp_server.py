"""
UC-MCP — mcp_server.py
Plain HTTP MCP Server

Implements the enforcement rules from agents.md (derived from
uc-mcp/README.md via R.I.C.E):

  1. Tool description states the exact document scope (HR/IT/Finance only).
  2. Tool description states what it refuses.
  3. inputSchema requires `question` as a non-empty string.
  4. Every failure path (validation, RAG refusal, exception) returns
     isError: true — content is never empty.
  5. HTTP 200 is returned for all JSON-RPC responses, including errors;
     only truly malformed transport uses non-200.

Run:    python3 mcp_server.py --port 8765
Test:   python3 test_client.py --port 8765

Protocol: JSON-RPC 2.0 over HTTP POST. No external dependencies beyond
Python stdlib.
"""

import json
import argparse
import sys
import os
from http.server import HTTPServer, BaseHTTPRequestHandler

# Import RAG — uses stub by default, swap to rag_server once yours works
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../uc-rag"))
try:
    # Try participant's rag_server first
    from rag_server import query as rag_query
    print("[mcp_server] Using participant rag_server.py")
except (ImportError, NotImplementedError):
    # Fall back to stub
    from stub_rag import query as rag_query
    print("[mcp_server] Using stub_rag.py (fallback)")

# Import LLM adapter
from llm_adapter import call_llm


# ── TOOL DEFINITION ──────────────────────────────────────────────────────────
# This is what the agent reads to decide when to call your tool.
# The description IS the enforcement — make it specific.
TOOL_DEFINITION = {
    "name": "query_policy_documents",
    "description": (
        "Answers questions about the City Municipal Corporation's (CMC) "
        "HR Leave Policy, IT Acceptable Use Policy, and Finance "
        "Reimbursement Policy ONLY. Returns an answer grounded in "
        "retrieved document chunks, each cited by source document name "
        "and chunk index. Does NOT answer questions outside these three "
        "documents (e.g. budgets, staffing, external regulations, "
        "general knowledge) — such questions receive a refusal response "
        "with isError: true instead of a guess."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "question": {
                "type": "string",
                "description": "The policy question to answer",
            }
        },
        "required": ["question"],
    },
}


# ── SKILL: query_policy_documents ────────────────────────────────────────────
def query_policy_documents(question) -> dict:
    """
    Call the RAG server with the question.
    Return MCP content format: {"content": [...], "isError": bool}

    Error handling (agents.md enforcement rules #3 and #4):
    - Missing/empty/non-string question -> isError: True, validation
      message, RAG is never called.
    - RAG refuses (no chunks above threshold / out of scope) -> isError:
      True, refusal template as the content text.
    - RAG raises an exception -> isError: True with the error message.
    - content is never an empty array, on success or failure.
    """
    if not isinstance(question, str) or not question.strip():
        return {
            "content": [{
                "type": "text",
                "text": "Invalid request: 'question' must be a non-empty string.",
            }],
            "isError": True,
        }

    try:
        result = rag_query(question, llm_call=call_llm)
    except Exception as exc:
        return {
            "content": [{
                "type": "text",
                "text": f"RAG server error: {exc}",
            }],
            "isError": True,
        }

    if result.get("refused"):
        return {
            "content": [{"type": "text", "text": result["answer"]}],
            "isError": True,
        }

    return {
        "content": [{"type": "text", "text": result["answer"]}],
        "isError": False,
    }


# ── SKILL: serve_mcp ─────────────────────────────────────────────────────────
class MCPHandler(BaseHTTPRequestHandler):
    """
    HTTP request handler implementing JSON-RPC 2.0.
    Handles POST requests to / with JSON-RPC body.

    - tools/list  -> return TOOL_DEFINITION
    - tools/call  -> call query_policy_documents, return result
    - unknown methods -> JSON-RPC error -32601
    - unknown tool name in tools/call -> JSON-RPC error -32602
    - malformed JSON body -> JSON-RPC error -32700
    - any other unhandled exception -> JSON-RPC error -32603

    Every response — success or error — is delivered over HTTP 200
    (enforcement rule #5). HTTP status codes below 200 are reserved for
    transport-level failures, which this handler does not raise.
    """

    def do_POST(self):
        try:
            content_length = int(self.headers.get("Content-Length", 0) or 0)
            raw_body = self.rfile.read(content_length) if content_length > 0 else b""

            try:
                request = json.loads(raw_body) if raw_body else {}
            except json.JSONDecodeError:
                self._send_jsonrpc(
                    None,
                    error={"code": -32700, "message": "Parse error: request body is not valid JSON"},
                )
                return

            req_id = request.get("id")
            method = request.get("method")
            params = request.get("params") or {}

            if method == "tools/list":
                self._send_jsonrpc(req_id, result={"tools": [TOOL_DEFINITION]})

            elif method == "tools/call":
                tool_name = params.get("name")
                if tool_name != TOOL_DEFINITION["name"]:
                    self._send_jsonrpc(
                        req_id,
                        error={"code": -32602, "message": f"Invalid params: unknown tool '{tool_name}'"},
                    )
                    return
                arguments = params.get("arguments") or {}
                result = query_policy_documents(arguments.get("question"))
                self._send_jsonrpc(req_id, result=result)

            else:
                self._send_jsonrpc(
                    req_id,
                    error={"code": -32601, "message": f"Method not found: {method}"},
                )

        except Exception as exc:  # last-resort guard — still HTTP 200 JSON-RPC
            self._send_jsonrpc(None, error={"code": -32603, "message": f"Internal error: {exc}"})

    def _send_jsonrpc(self, req_id, result=None, error=None):
        response = {"jsonrpc": "2.0", "id": req_id}
        if error is not None:
            response["error"] = error
        else:
            response["result"] = result

        body = json.dumps(response).encode("utf-8")
        # HTTP 200 for every JSON-RPC response, including errors.
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        # Suppress default HTTP logging — use print for clarity
        print(f"[mcp_server] {args[0]} {args[1]}")


# ── MAIN ─────────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="UC-MCP Plain HTTP MCP Server")
    parser.add_argument("--port", type=int, default=8765,
                        help="Port to listen on (default: 8765)")
    args = parser.parse_args()

    # Verify RAG index exists — check whichever backend actually got imported
    # above (participant's rag_server.py uses ./chroma_db; the stub uses
    # ./stub_chroma_db). Checking the wrong one here was a copy-paste leftover
    # from the starter file that produced a false "index not found" warning
    # even when the real index was present.
    index_dirname = "chroma_db" if rag_query.__module__ == "rag_server" else "stub_chroma_db"
    db_path = os.path.join(os.path.dirname(__file__), f"../uc-rag/{index_dirname}")
    if not os.path.exists(db_path):
        print("[mcp_server] WARNING: RAG index not found.")
        print(f"[mcp_server] Run first: python3 ../uc-rag/{'rag_server' if rag_query.__module__ == 'rag_server' else 'stub_rag'}.py --build-index")
        print("[mcp_server] Starting anyway — queries will fail until index is built.")

    server = HTTPServer(("localhost", args.port), MCPHandler)
    print(f"[mcp_server] MCP server running on http://localhost:{args.port}")
    print(f"[mcp_server] Test with: python3 test_client.py --port {args.port}")
    print(f"[mcp_server] Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[mcp_server] Stopped.")


if __name__ == "__main__":
    main()

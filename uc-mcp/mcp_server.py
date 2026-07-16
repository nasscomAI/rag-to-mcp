"""
UC-MCP — mcp_server.py
Plain HTTP MCP Server — Starter File

Build this using your AI coding tool:
1. Share agents.md, skills.md, and uc-mcp/README.md with your AI tool
2. Ask it to implement this file following the MCP protocol
   described in the README
3. Run with: python3 mcp_server.py --port 8765
4. Test with: python3 test_client.py --port 8765

Protocol: JSON-RPC 2.0 over HTTP POST
No external dependencies beyond Python stdlib.

Methods to implement:
  tools/list  — return the tool definition for query_policy_documents
  tools/call  — execute query_policy_documents, return JSON-RPC response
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
        "Answers CMC staff questions about exactly three policy documents: "
        "the HR Leave Policy (leave entitlements, approvals, encashment), "
        "the IT Acceptable Use Policy (corporate/personal device rules, "
        "passwords, data handling), and the Finance Reimbursement Policy "
        "(travel, WFH equipment, training, mobile/internet reimbursement). "
        "Every answer is grounded in and cites the retrieved document "
        "chunks (source document + chunk index) — it never answers from "
        "general knowledge. Do NOT call this tool for questions outside "
        "these three documents (e.g. budget forecasts, hiring, org "
        "strategy, flexible-working culture, or anything not covered by "
        "HR leave, IT acceptable use, or finance reimbursement policy) — "
        "such questions return isError: true with a refusal message "
        "instead of a guessed answer."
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
def query_policy_documents(question: str) -> dict:
    """
    Call the RAG server with the question.
    Return MCP content format: {"content": [...], "isError": bool}

    Error handling:
    - If RAG refuses (no chunks above threshold) → isError: True
    - If RAG raises exception → isError: True with error message
    """
    if not isinstance(question, str) or not question.strip():
        return {
            "content": [{"type": "text", "text": "question is required and must be a non-empty string."}],
            "isError": True,
        }

    try:
        result = rag_query(question, llm_call=call_llm)
    except Exception as exc:
        return {
            "content": [{"type": "text", "text": f"query_policy_documents failed: {exc}"}],
            "isError": True,
        }

    return {
        "content": [{"type": "text", "text": result["answer"]}],
        "isError": bool(result.get("refused", False)),
    }


# ── SKILL: serve_mcp ─────────────────────────────────────────────────────────
class MCPHandler(BaseHTTPRequestHandler):
    """
    HTTP request handler implementing JSON-RPC 2.0.
    Handles POST requests to / with JSON-RPC body.

    Implement:
    - tools/list  → return TOOL_DEFINITION
    - tools/call  → call query_policy_documents, return result
    - unknown methods → JSON-RPC error -32601
    """

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", 0) or 0)
            raw_body = self.rfile.read(length) if length else b""
            try:
                request = json.loads(raw_body.decode("utf-8")) if raw_body else {}
            except (json.JSONDecodeError, UnicodeDecodeError):
                self._send_jsonrpc(self._error(None, -32700, "Parse error: invalid JSON"))
                return

            req_id = request.get("id")
            method = request.get("method")
            params = request.get("params") or {}

            if method == "tools/list":
                response = {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {"tools": [TOOL_DEFINITION]},
                }

            elif method == "tools/call":
                tool_name = params.get("name")
                if tool_name != TOOL_DEFINITION["name"]:
                    response = self._error(req_id, -32602, f"Invalid params: unknown tool '{tool_name}'")
                else:
                    arguments = params.get("arguments") or {}
                    result = query_policy_documents(arguments.get("question"))
                    response = {"jsonrpc": "2.0", "id": req_id, "result": result}

            else:
                response = self._error(req_id, -32601, f"Method not found: {method}")

            self._send_jsonrpc(response)

        except Exception as exc:
            # Any unexpected failure still comes back as a JSON-RPC error
            # over HTTP 200, never an unhandled 500.
            self._send_jsonrpc(self._error(None, -32603, f"Internal error: {exc}"))

    @staticmethod
    def _error(req_id, code, message):
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}

    def _send_jsonrpc(self, payload):
        body = json.dumps(payload).encode("utf-8")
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

    # Verify RAG index exists (whichever backend got imported above)
    candidate_paths = [
        os.path.join(os.path.dirname(__file__), "../uc-rag/chroma_db"),
        os.path.join(os.path.dirname(__file__), "../uc-rag/stub_chroma_db"),
    ]
    if not any(os.path.exists(p) for p in candidate_paths):
        print("[mcp_server] WARNING: RAG index not found.")
        print("[mcp_server] Run first: python3 ../uc-rag/rag_server.py --build-index")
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

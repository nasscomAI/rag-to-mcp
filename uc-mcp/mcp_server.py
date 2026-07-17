"""
UC-MCP — mcp_server.py
Plain HTTP MCP Server implementing JSON-RPC 2.0 over HTTP POST.

Run:  python3 mcp_server.py --port 8765
Test: python3 test_client.py --port 8765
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
# The description IS the enforcement — it must be specific.
TOOL_DEFINITION = {
    "name": "query_policy_documents",
    "description": (
        "Answers questions about CMC (City Municipal Corporation) HR Leave "
        "Policy, IT Acceptable Use Policy, and Finance Reimbursement Policy "
        "only. Returns an answer grounded in and citing the retrieved policy "
        "document chunks (document name + chunk index). For any question "
        "outside these three documents — budget forecasts, other "
        "departments, general HR advice not in these policies, etc. — "
        "returns a refusal (isError: true) instead of guessing. Call this "
        "tool only for questions about CMC HR leave, IT acceptable use, or "
        "finance reimbursement rules."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "question": {
                "type": "string",
                "description": (
                    "The policy question to answer. Must be a non-empty "
                    "string about CMC HR leave, IT acceptable use, or "
                    "finance reimbursement policy."
                ),
            }
        },
        "required": ["question"],
    },
}


# ── SKILL: query_policy_documents ────────────────────────────────────────────
def _content(text: str, is_error: bool) -> dict:
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


def query_policy_documents(question) -> dict:
    """
    Call the RAG server with the question.
    Return MCP content format: {"content": [...], "isError": bool}

    Error handling:
    - Missing/empty/non-string question -> isError: True, before calling RAG
    - If RAG refuses (no chunks above threshold / out of scope) -> isError: True
    - If RAG raises exception -> isError: True with error message
    """
    if not isinstance(question, str) or not question.strip():
        return _content(
            "Invalid input: 'question' must be a non-empty string.", is_error=True
        )

    try:
        result = rag_query(question, llm_call=call_llm)
    except Exception as e:
        return _content(f"RAG server error: {e}", is_error=True)

    if result.get("refused"):
        return _content(result["answer"], is_error=True)

    answer = result["answer"]
    if result.get("cited_chunks"):
        sources = ", ".join(
            f"{c['doc_name']}::chunk_{c['chunk_index']}" for c in result["cited_chunks"]
        )
        answer = f"{answer}\n\nSources: {sources}"

    return _content(answer, is_error=False)


# ── SKILL: serve_mcp ─────────────────────────────────────────────────────────
class MCPHandler(BaseHTTPRequestHandler):
    """
    HTTP request handler implementing JSON-RPC 2.0.
    Handles POST requests to / with JSON-RPC body.

    tools/list  -> return TOOL_DEFINITION
    tools/call  -> call query_policy_documents, return result
    unknown methods -> JSON-RPC error -32601
    """

    def _send_json(self, payload: dict, status: int = 200):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _rpc_error(self, req_id, code: int, message: str):
        # JSON-RPC application errors still return HTTP 200 — only
        # transport-level failures use non-200 status.
        self._send_json({
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": code, "message": message},
        }, status=200)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        raw_body = self.rfile.read(length) if length else b""

        try:
            request = json.loads(raw_body.decode("utf-8")) if raw_body else {}
        except json.JSONDecodeError:
            self._rpc_error(None, -32700, "Parse error: invalid JSON")
            return

        req_id = request.get("id")
        method = request.get("method")
        params = request.get("params") or {}

        if method == "tools/list":
            self._send_json({
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"tools": [TOOL_DEFINITION]},
            })
            return

        if method == "tools/call":
            tool_name = params.get("name")
            if tool_name != TOOL_DEFINITION["name"]:
                self._rpc_error(req_id, -32602, f"Unknown tool: {tool_name!r}")
                return
            question = (params.get("arguments") or {}).get("question")
            result = query_policy_documents(question)
            self._send_json({"jsonrpc": "2.0", "id": req_id, "result": result})
            return

        self._rpc_error(req_id, -32601, f"Method not found: {method!r}")

    def log_message(self, format, *args):
        # Suppress default HTTP logging — use print for clarity
        print(f"[mcp_server] {args[0]} {args[1]}")


# ── MAIN ─────────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="UC-MCP Plain HTTP MCP Server")
    parser.add_argument("--port", type=int, default=8765,
                        help="Port to listen on (default: 8765)")
    args = parser.parse_args()

    # Verify RAG index exists
    db_path = os.path.join(os.path.dirname(__file__), "../uc-rag/chroma_db")
    stub_db_path = os.path.join(os.path.dirname(__file__), "../uc-rag/stub_chroma_db")
    if not os.path.exists(db_path) and not os.path.exists(stub_db_path):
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

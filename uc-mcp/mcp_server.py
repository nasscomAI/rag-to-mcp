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
        "Answers employee policy questions grounded only in retrieved chunks from "
        "THREE CMC documents — the HR Leave Policy, the IT Acceptable Use Policy, and "
        "the Finance Reimbursement Policy. Returns cited answers with the source "
        "document name and chunk index. Refuses (with isError=true) any question "
        "outside these three documents — e.g. budget forecasts, general HR/IT/finance "
        "topics not present in the provided texts — and never answers from outside "
        "knowledge."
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
    - If question is empty/whitespace -> isError: True
    - If RAG refuses (no chunks above threshold) -> isError: True with refusal text
    - If RAG raises exception -> isError: True with error message
    - Never return an empty content array on failure.
    """
    if not question or not str(question).strip():
        return {
            "content": [
                {
                    "type": "text",
                    "text": (
                        "Refusal: 'question' must be a non-empty string within the scope "
                        "of the CMC HR Leave, IT Acceptable Use, or Finance Reimbursement "
                        "policies."
                    ),
                }
            ],
            "isError": True,
        }

    try:
        result = rag_query(question, llm_call=call_llm)
    except Exception as e:
        return {
            "content": [
                {"type": "text", "text": f"Tool error: failed to query policy documents: {e}"}
            ],
            "isError": True,
        }

    if result.get("refused"):
        return {
            "content": [{"type": "text", "text": result.get("answer", "Refused.")}],
            "isError": True,
        }

    return {
        "content": [{"type": "text", "text": result.get("answer", "")}],
        "isError": False,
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

    def _send_jsonrpc(self, req_id, result=None, error=None, http_status=200):
        """Write a JSON-RPC 2.0 response. All JSON-RPC responses use HTTP 200;
        application errors are carried as JSON-RPC error objects, not 4xx/5xx."""
        if error is not None:
            payload = {"jsonrpc": "2.0", "id": req_id, "error": error}
        else:
            payload = {"jsonrpc": "2.0", "id": req_id, "result": result}
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(http_status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length) if length > 0 else b""

        try:
            request = json.loads(raw.decode("utf-8")) if raw else {}
        except json.JSONDecodeError:
            self._send_jsonrpc(None, error={"code": -32700, "message": "Parse error"})
            return

        method = request.get("method")
        req_id = request.get("id")
        params = request.get("params", {}) or {}

        if method == "tools/list":
            self._send_jsonrpc(req_id, result={"tools": [TOOL_DEFINITION]})
            return

        if method == "tools/call":
            name = params.get("name")
            if name != TOOL_DEFINITION["name"]:
                self._send_jsonrpc(req_id, error={"code": -32602, "message": f"Unknown tool: {name}"})
                return
            arguments = params.get("arguments", {}) or {}
            mcp_result = query_policy_documents(arguments.get("question", ""))
            self._send_jsonrpc(req_id, result=mcp_result)
            return

        self._send_jsonrpc(req_id, error={"code": -32601, "message": f"Method not found: {method}"})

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
    if not os.path.exists(db_path):
        print("[mcp_server] WARNING: RAG index not found.")
        print("[mcp_server] Run first: python3 ../uc-rag/stub_rag.py --build-index")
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

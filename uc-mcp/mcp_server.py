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
        "Answers questions about CMC HR Leave Policy (HR-POL-001), "
        "IT Acceptable Use Policy (IT-POL-003), and Finance Reimbursement "
        "Policy (FIN-POL-007) only. Returns cited answers grounded in "
        "retrieved document chunks. For questions outside these three "
        "documents, returns a refusal with isError: true."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "question": {
                "type": "string",
                "description": "The policy question to answer (required, non-empty)",
            }
        },
        "required": ["question"],
    },
}


# ── SKILL: query_policy_documents ────────────────────────────────────────────
def query_policy_documents(question: str) -> dict:
    if not question or not question.strip():
        return {
            "content": [{"type": "text", "text": "Question must be a non-empty string."}],
            "isError": True,
        }
    try:
        result = rag_query(question, llm_call=call_llm)
        if result.get("refused"):
            return {
                "content": [{"type": "text", "text": result.get("answer", "No answer available.")}],
                "isError": True,
            }
        return {
            "content": [{"type": "text", "text": result.get("answer", "")}],
            "isError": False,
        }
    except Exception as e:
        return {
            "content": [{"type": "text", "text": f"Error querying policy documents: {str(e)}"}],
            "isError": True,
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
        content_length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_length)
        try:
            request = json.loads(body)
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._send_jsonrpc_error(None, -32700, "Parse error")
            return

        req_id = request.get("id")
        method = request.get("method", "")
        params = request.get("params", {})

        if method == "tools/list":
            self._send_jsonrpc_result(req_id, {"tools": [TOOL_DEFINITION]})
        elif method == "tools/call":
            tool_name = params.get("name", "")
            arguments = params.get("arguments", {})
            if tool_name != TOOL_DEFINITION["name"]:
                self._send_jsonrpc_error(req_id, -32601, f"Method not found: {tool_name}")
                return
            question = arguments.get("question", "")
            result = query_policy_documents(question)
            self._send_jsonrpc_result(req_id, result)
        else:
            self._send_jsonrpc_error(req_id, -32601, f"Method not found: {method}")

    def _send_jsonrpc_result(self, req_id, result):
        response = {"jsonrpc": "2.0", "id": req_id, "result": result}
        self._write_response(response)

    def _send_jsonrpc_error(self, req_id, code, message):
        response = {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}
        self._write_response(response)

    def _write_response(self, response):
        data = json.dumps(response).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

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
    base = os.path.dirname(__file__)
    index_paths = [
        os.path.join(base, "../uc-rag/chroma_db"),
        os.path.join(base, "../uc-rag/stub_chroma_db"),
    ]
    if not any(os.path.exists(p) for p in index_paths):
        print("[mcp_server] WARNING: No RAG index found.")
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

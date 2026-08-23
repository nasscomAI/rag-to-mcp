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
        "Answers questions about CMC HR Leave Policy, IT Acceptable Use Policy, "
        "and Finance Reimbursement Policy only. Retrieves relevant document "
        "chunks and returns an answer grounded in and cited to those chunks "
        "(document name + chunk index) — never a claim outside the retrieved "
        "text. Questions outside these three documents (e.g. budget forecasts, "
        "general company culture, anything not covered by HR leave, IT "
        "acceptable use, or Finance reimbursement) return a refusal, not a "
        "guess."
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
    if not question or not question.strip():
        return {
            "content": [{"type": "text", "text": "Error: 'question' must be a non-empty string."}],
            "isError": True,
        }

    try:
        result = rag_query(question, llm_call=call_llm)
    except Exception as exc:  # noqa: BLE001 — surface as isError, never crash the server
        return {
            "content": [{"type": "text", "text": f"Error: RAG query failed: {exc}"}],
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

    def _write_json(self, payload: dict):
        # Every JSON-RPC response — success or error — goes out over HTTP 200.
        # Only a transport-level failure (unreadable body, wrong method) would
        # use a different status code, and this server doesn't have one.
        body = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length) if length else b""

        try:
            request = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            self._write_json({
                "jsonrpc": "2.0", "id": None,
                "error": {"code": -32700, "message": "Parse error: invalid JSON"},
            })
            return

        req_id = request.get("id")
        method = request.get("method")
        params = request.get("params") or {}

        if method == "tools/list":
            self._write_json({
                "jsonrpc": "2.0", "id": req_id,
                "result": {"tools": [TOOL_DEFINITION]},
            })
            return

        if method == "tools/call":
            tool_name = params.get("name")
            arguments = params.get("arguments") or {}

            if tool_name != TOOL_DEFINITION["name"]:
                self._write_json({
                    "jsonrpc": "2.0", "id": req_id,
                    "error": {"code": -32602, "message": f"Unknown tool: {tool_name}"},
                })
                return

            result = query_policy_documents(arguments.get("question", ""))
            self._write_json({"jsonrpc": "2.0", "id": req_id, "result": result})
            return

        # Unknown method
        self._write_json({
            "jsonrpc": "2.0", "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        })

    def log_message(self, format, *args):
        # Suppress default HTTP logging — use print for clarity
        print(f"[mcp_server] {args[0]} {args[1]}")


# ── MAIN ─────────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="UC-MCP Plain HTTP MCP Server")
    parser.add_argument("--port", type=int, default=8765,
                        help="Port to listen on (default: 8765)")
    args = parser.parse_args()

    # Verify RAG index exists — either the participant's own index or the
    # stub's fallback index, whichever rag_query above ended up importing.
    uc_rag_dir = os.path.join(os.path.dirname(__file__), "../uc-rag")
    own_index = os.path.exists(os.path.join(uc_rag_dir, "chroma_db"))
    stub_index = os.path.exists(os.path.join(uc_rag_dir, "stub_chroma_db"))
    if not (own_index or stub_index):
        print("[mcp_server] WARNING: RAG index not found.")
        print("[mcp_server] Run first: python3 ../uc-rag/rag_server.py --build-index")
        print("[mcp_server] Starting anyway — queries will fail until index is built.")
    else:
        # Load the embedder and open the collection now, synchronously, so
        # the first real request doesn't pay a multi-second cold-start cost
        # against a client's request timeout (test_client.py uses 10s).
        print("[mcp_server] Warming up embedder + index...")
        try:
            from rag_server import get_embedder, get_collection
            get_embedder()
            get_collection()
            print("[mcp_server] Warm-up complete.")
        except Exception as exc:
            print(f"[mcp_server] Warm-up skipped ({exc}) — first query may be slow.")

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

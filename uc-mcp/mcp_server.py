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

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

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
        "Answers questions about City Municipal Corporation (CMC) policy "
        "documents ONLY: the HR Leave Policy, IT Acceptable Use Policy, and "
        "Finance Reimbursement Policy. Returns an answer grounded in and "
        "citing the retrieved policy document chunks — never from general "
        "knowledge. Does NOT answer questions outside these three documents "
        "(for example budget forecasts, project timelines, staffing plans, "
        "or anything not covered by HR leave, IT acceptable use, or finance "
        "reimbursement rules) — those return isError: true with a refusal "
        "message instead of a guess."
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
    try:
        result = rag_query(question, llm_call=call_llm)
    except Exception as e:
        return {
            "content": [{"type": "text", "text": f"Internal error while querying policy documents: {e}"}],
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

    def _send_json(self, http_status: int, payload: dict):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(http_status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", 0) or 0)
            raw_body = self.rfile.read(length) if length > 0 else b""
        except (ValueError, OSError) as e:
            self._send_json(200, {
                "jsonrpc": "2.0", "id": None,
                "error": {"code": -32700, "message": f"Parse error: {e}"},
            })
            return

        try:
            request = json.loads(raw_body.decode("utf-8")) if raw_body else {}
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            self._send_json(200, {
                "jsonrpc": "2.0", "id": None,
                "error": {"code": -32700, "message": f"Parse error: {e}"},
            })
            return

        req_id = request.get("id")
        method = request.get("method")

        try:
            if method == "tools/list":
                response = {
                    "jsonrpc": "2.0", "id": req_id,
                    "result": {"tools": [TOOL_DEFINITION]},
                }
            elif method == "tools/call":
                params = request.get("params") or {}
                name = params.get("name")
                arguments = params.get("arguments") or {}
                question = arguments.get("question")

                if name != TOOL_DEFINITION["name"]:
                    response = {
                        "jsonrpc": "2.0", "id": req_id,
                        "error": {"code": -32602, "message": f"Unknown tool: {name!r}"},
                    }
                elif not isinstance(question, str) or not question.strip():
                    response = {
                        "jsonrpc": "2.0", "id": req_id,
                        "error": {"code": -32602, "message": "Invalid params: 'question' must be a non-empty string"},
                    }
                else:
                    response = {
                        "jsonrpc": "2.0", "id": req_id,
                        "result": query_policy_documents(question),
                    }
            else:
                response = {
                    "jsonrpc": "2.0", "id": req_id,
                    "error": {"code": -32601, "message": f"Method not found: {method!r}"},
                }
        except Exception as e:
            response = {
                "jsonrpc": "2.0", "id": req_id,
                "error": {"code": -32603, "message": f"Internal error: {e}"},
            }

        self._send_json(200, response)

    def log_message(self, format, *args):
        # Suppress default HTTP logging — use print for clarity
        print(f"[mcp_server] {args[0]} {args[1]}")


# ── MAIN ─────────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="UC-MCP Plain HTTP MCP Server")
    parser.add_argument("--port", type=int, default=8765,
                        help="Port to listen on (default: 8765)")
    args = parser.parse_args()

    # Verify RAG index exists (participant's rag_server index, or the stub's)
    rag_db = os.path.join(os.path.dirname(__file__), "../uc-rag/chroma_db")
    stub_db = os.path.join(os.path.dirname(__file__), "../uc-rag/stub_chroma_db")
    if not os.path.exists(rag_db) and not os.path.exists(stub_db):
        print("[mcp_server] WARNING: RAG index not found.")
        print("[mcp_server] Run first: python3 ../uc-rag/rag_server.py --build-index")
        print("[mcp_server] Starting anyway — queries will fail until index is built.")

    # Warm up the embedding model before accepting connections — loading it
    # lazily on the first request took longer than test_client.py's 10s
    # socket timeout, aborting the very first tools/call.
    print("[mcp_server] Warming up RAG server (loading embedding model)...")
    try:
        rag_query("__mcp_server_warmup__ this text matches no policy document", llm_call=None)
    except Exception as e:
        print(f"[mcp_server] Warm-up call raised (harmless, model is loaded): {e}")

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

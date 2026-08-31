"""
UC-MCP — mcp_server.py
Plain HTTP MCP Server Implementation
Protocol: JSON-RPC 2.0 over HTTP POST
No external dependencies beyond Python stdlib.
"""

import json
import argparse
import sys
import os
from http.server import HTTPServer, BaseHTTPRequestHandler

# Import RAG — uses participant rag_server if available, falls back to stub_rag
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../uc-rag"))
try:
    from rag_server import query as rag_query
    print("[mcp_server] Using participant rag_server.py")
except (ImportError, AttributeError, NotImplementedError):
    from stub_rag import query as rag_query
    print("[mcp_server] Using stub_rag.py (fallback)")

# Import LLM adapter
from llm_adapter import call_llm


# ── TOOL DEFINITION ──────────────────────────────────────────────────────────
TOOL_DEFINITION = {
    "name": "query_policy_documents",
    "description": (
        "Answers questions about CMC HR Leave Policy, IT Acceptable Use Policy, "
        "and Finance Reimbursement Policy only. Returns cited answers grounded in "
        "retrieved document chunks. Questions outside these three policy documents "
        "are out-of-scope and will be refused."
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
    - If question is missing or empty → isError: True
    - If RAG refuses (no chunks above threshold) → isError: True
    - If RAG raises exception → isError: True with error message
    """
    if not question or not isinstance(question, str) or not question.strip():
        return {
            "content": [{
                "type": "text",
                "text": "Error: 'question' parameter must be a non-empty string."
            }],
            "isError": True,
        }

    try:
        rag_result = rag_query(question.strip(), llm_call=call_llm)
        is_refused = bool(rag_result.get("refused", False))
        answer_text = rag_result.get("answer", "")

        return {
            "content": [{
                "type": "text",
                "text": answer_text,
            }],
            "isError": is_refused,
        }
    except Exception as e:
        return {
            "content": [{
                "type": "text",
                "text": f"Error processing query: {str(e)}"
            }],
            "isError": True,
        }


# ── SKILL: serve_mcp ─────────────────────────────────────────────────────────
class MCPHandler(BaseHTTPRequestHandler):
    """
    HTTP request handler implementing JSON-RPC 2.0 over HTTP POST.
    Always returns HTTP status 200 for JSON-RPC level responses and errors.
    """

    def _send_json_response(self, data: dict, status: int = 200):
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_jsonrpc_error(self, req_id, code: int, message: str):
        response = {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {
                "code": code,
                "message": message,
            }
        }
        self._send_json_response(response, status=200)

    def do_POST(self):
        try:
            content_length = int(self.headers.get("Content-Length", 0))
            body_bytes = self.rfile.read(content_length)

            try:
                payload = json.loads(body_bytes.decode("utf-8"))
            except Exception:
                self._send_jsonrpc_error(None, -32700, "Parse error")
                return

            if not isinstance(payload, dict):
                self._send_jsonrpc_error(None, -32700, "Parse error")
                return

            req_id = payload.get("id")
            method = payload.get("method")

            if method == "tools/list":
                response = {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "tools": [TOOL_DEFINITION]
                    }
                }
                self._send_json_response(response, status=200)

            elif method == "tools/call":
                params = payload.get("params", {})
                tool_name = params.get("name")
                args = params.get("arguments", {})

                if tool_name == "query_policy_documents":
                    question = args.get("question", "") if isinstance(args, dict) else ""
                    result = query_policy_documents(question)
                    response = {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": result
                    }
                    self._send_json_response(response, status=200)
                else:
                    self._send_jsonrpc_error(req_id, -32601, f"Tool '{tool_name}' not found")

            else:
                self._send_jsonrpc_error(req_id, -32601, "Method not found")

        except Exception as e:
            self._send_jsonrpc_error(None, -32603, f"Internal error: {str(e)}")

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
    stub_db = os.path.join(os.path.dirname(__file__), "../uc-rag/stub_chroma_db")
    if not os.path.exists(db_path) and not os.path.exists(stub_db):
        print("[mcp_server] WARNING: RAG index not found.")
        print("[mcp_server] Run first: python3 ../uc-rag/rag_server.py --build-index")

    server = HTTPServer(("", args.port), MCPHandler)
    print(f"[mcp_server] MCP server running on http://localhost:{args.port}")
    print(f"[mcp_server] Test with: python3 test_client.py --port {args.port}")
    print(f"[mcp_server] Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[mcp_server] Stopped.")


if __name__ == "__main__":
    main()

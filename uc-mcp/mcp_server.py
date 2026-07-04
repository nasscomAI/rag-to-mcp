"""
UC-MCP — mcp_server.py
Plain HTTP MCP Server — Completed implementation
"""

import json
import argparse
import sys
import os
from http.server import HTTPServer, BaseHTTPRequestHandler

# Import RAG — uses stub by default, swap to rag_server once yours works
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../uc-rag"))
try:
    from rag_server import query as rag_query
    print("[mcp_server] Using participant rag_server.py")
except (ImportError, NotImplementedError):
    from stub_rag import query as rag_query
    print("[mcp_server] Using stub_rag.py (fallback)")

from llm_adapter import call_llm

TOOL_DEFINITION = {
    "name": "query_policy_documents",
    "description": (
        "Answers questions only about the CMC HR Leave Policy, IT Acceptable Use Policy, "
        "and Finance Reimbursement Policy. Returns a cited answer grounded in retrieved "
        "document chunks. Questions outside these three documents receive a refusal."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "question": {
                "type": "string",
                "description": "A non-empty policy question about CMC HR, IT, or Finance documents.",
            }
        },
        "required": ["question"],
    },
}


def query_policy_documents(question: str) -> dict:
    if not isinstance(question, str) or not question.strip():
        return {
            "content": [{"type": "text", "text": "The question must be a non-empty string."}],
            "isError": True,
        }

    try:
        result = rag_query(question, llm_call=call_llm)
        answer = result.get("answer", "")
        if result.get("refused"):
            return {"content": [{"type": "text", "text": answer}], "isError": True}
        return {"content": [{"type": "text", "text": answer}], "isError": False}
    except Exception as exc:
        return {
            "content": [{"type": "text", "text": f"[ERROR] {str(exc)}"}],
            "isError": True,
        }


class MCPHandler(BaseHTTPRequestHandler):
    def _send_json(self, response: dict):
        body = json.dumps(response).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        content_length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_length).decode("utf-8")

        try:
            request = json.loads(body)
        except json.JSONDecodeError:
            response = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "Parse error"},
            }
            self._send_json(response)
            return

        request_id = request.get("id")
        method = request.get("method")
        params = request.get("params", {})

        if method == "tools/list":
            response = {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {"tools": [TOOL_DEFINITION]},
            }
            self._send_json(response)
            return

        if method == "tools/call":
            if not isinstance(params, dict):
                response = {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "error": {"code": -32602, "message": "Invalid params"},
                }
                self._send_json(response)
                return

            tool_name = params.get("name")
            arguments = params.get("arguments", {})
            if tool_name != "query_policy_documents":
                response = {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "error": {"code": -32602, "message": "Invalid tool name"},
                }
                self._send_json(response)
                return

            question = arguments.get("question")
            if not isinstance(question, str) or not question.strip():
                response = {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "error": {"code": -32602, "message": "Missing or invalid question"},
                }
                self._send_json(response)
                return

            result = query_policy_documents(question)
            response = {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": result,
            }
            self._send_json(response)
            return

        response = {
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {"code": -32601, "message": "Method not found"},
        }
        self._send_json(response)

    def log_message(self, format, *args):
        print(f"[mcp_server] {format % args}")


def main():
    parser = argparse.ArgumentParser(description="UC-MCP Plain HTTP MCP Server")
    parser.add_argument("--port", type=int, default=8765,
                        help="Port to listen on (default: 8765)")
    args = parser.parse_args()

    db_path = os.path.join(os.path.dirname(__file__), "../uc-rag/stub_chroma_db")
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

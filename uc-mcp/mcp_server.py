"""
UC-MCP — Plain HTTP MCP Server

Implements JSON-RPC 2.0 over HTTP POST and exposes a scoped CMC policy
retrieval tool backed by UC-RAG.
"""
import argparse
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "uc-rag"))
from rag_server import _get_embedder, query as rag_query
from llm_adapter import call_llm

TOOL_DEFINITION = {
    "name": "query_policy_documents",
    "description": (
        "Answers questions about the CMC HR Leave Policy, IT Acceptable Use Policy, "
        "and Finance Reimbursement Policy only. Returns answers grounded in cited "
        "retrieved policy chunks. Questions outside these three documents return a refusal."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "question": {
                "type": "string",
                "description": "A non-empty question about the three supported CMC policy documents.",
                "minLength": 1,
            }
        },
        "required": ["question"],
        "additionalProperties": False,
    },
}


def query_policy_documents(question: str) -> dict:
    """Call UC-RAG and format its answer as MCP content."""
    if not isinstance(question, str) or not question.strip():
        return {
            "content": [{"type": "text", "text": "question must be a non-empty string."}],
            "isError": True,
        }
    try:
        result = rag_query(question.strip(), llm_call=call_llm)
        answer = result["answer"]
        if result.get("refused"):
            return {"content": [{"type": "text", "text": answer}], "isError": True}
        return {"content": [{"type": "text", "text": answer}], "isError": False}
    except Exception as error:
        return {
            "content": [{"type": "text", "text": f"Policy retrieval failed: {error}"}],
            "isError": True,
        }


def _jsonrpc_result(request_id, result: dict) -> dict:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _jsonrpc_error(request_id, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


class MCPHandler(BaseHTTPRequestHandler):
    """HTTP request handler implementing JSON-RPC 2.0 methods tools/list and tools/call."""

    def _send_json(self, payload: dict, status: int = 200):
        encoded = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def do_POST(self):
        try:
            content_length = int(self.headers.get("Content-Length", "0"))
            if content_length <= 0:
                self._send_json(_jsonrpc_error(None, -32700, "Parse error: request body is empty"))
                return
            request = json.loads(self.rfile.read(content_length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
            self._send_json(_jsonrpc_error(None, -32700, "Parse error"))
            return

        if not isinstance(request, dict) or request.get("jsonrpc") != "2.0" or not isinstance(request.get("method"), str):
            self._send_json(_jsonrpc_error(request.get("id") if isinstance(request, dict) else None, -32600, "Invalid Request"))
            return

        request_id = request.get("id")
        method = request["method"]
        params = request.get("params", {})
        if not isinstance(params, dict):
            self._send_json(_jsonrpc_error(request_id, -32602, "Invalid params"))
            return

        if method == "tools/list":
            self._send_json(_jsonrpc_result(request_id, {"tools": [TOOL_DEFINITION]}))
            return

        if method == "tools/call":
            if params.get("name") != "query_policy_documents":
                self._send_json(_jsonrpc_error(request_id, -32602, "Unknown tool"))
                return
            arguments = params.get("arguments")
            if not isinstance(arguments, dict):
                self._send_json(_jsonrpc_error(request_id, -32602, "Invalid tool arguments"))
                return
            self._send_json(_jsonrpc_result(request_id, query_policy_documents(arguments.get("question"))))
            return

        self._send_json(_jsonrpc_error(request_id, -32601, "Method not found"))

    def do_GET(self):
        self._send_json(_jsonrpc_error(None, -32600, "Only HTTP POST is supported"), status=405)

    def log_message(self, format, *args):
        print(f"[mcp_server] {args[0]} {args[1]}")


def main():
    parser = argparse.ArgumentParser(description="UC-MCP Plain HTTP MCP Server")
    parser.add_argument("--port", type=int, default=8765, help="Port to listen on (default: 8765)")
    args = parser.parse_args()

    print("[mcp_server] Loading retrieval model...")
    _get_embedder()
    server = HTTPServer(("localhost", args.port), MCPHandler)
    print(f"[mcp_server] MCP server running on http://localhost:{args.port}")
    print(f"[mcp_server] Test with: python3 test_client.py --port {args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[mcp_server] Stopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()

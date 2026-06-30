"""
UC-MCP — Plain HTTP MCP Server
Exposes RAG as an MCP tool via JSON-RPC 2.0 over HTTP.
"""
import json
import argparse
import sys
import os
from http.server import HTTPServer, BaseHTTPRequestHandler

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
        "Answers questions about CMC HR Leave Policy (HR-POL-001), "
        "IT Acceptable Use Policy (IT-POL-003), and Finance "
        "Reimbursement Policy (FIN-POL-007) only. Returns cited "
        "answers grounded in retrieved policy document chunks. "
        "Returns a refusal for questions outside these three documents."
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


def query_policy_documents(question: str) -> dict:
    if not question or not question.strip():
        return {
            "content": [{"type": "text", "text": "Question must be a non-empty string."}],
            "isError": True,
        }
    try:
        result = rag_query(question, llm_call=call_llm)
    except Exception as e:
        return {
            "content": [{"type": "text", "text": f"RAG server error: {str(e)}"}],
            "isError": True,
        }

    if result.get("refused"):
        return {
            "content": [{"type": "text", "text": result.get("answer", "No answer available.")}],
            "isError": True,
        }

    answer = result.get("answer", "")
    sources = result.get("cited_chunks", [])
    if sources:
        source_lines = []
        for s in sources:
            source_lines.append(
                f"[{s['doc_name']}, chunk {s['chunk_index']}] "
                f"score={s['score']}"
            )
        answer += "\n\nSources:\n" + "\n".join(source_lines)

    return {
        "content": [{"type": "text", "text": answer}],
        "isError": False,
    }


class MCPHandler(BaseHTTPRequestHandler):

    def do_POST(self):
        content_length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_length)

        try:
            request = json.loads(body)
        except (json.JSONDecodeError, ValueError):
            self._send_jsonrpc_error(None, -32700, "Parse error")
            return

        req_id = request.get("id")
        method = request.get("method")
        params = request.get("params", {})

        if not method:
            self._send_jsonrpc_error(req_id, -32600, "Invalid Request")
            return

        if method == "tools/list":
            self._send_jsonrpc_result(req_id, {"tools": [TOOL_DEFINITION]})

        elif method == "tools/call":
            name = params.get("name") if isinstance(params, dict) else None
            arguments = params.get("arguments", {}) if isinstance(params, dict) else {}

            if name != "query_policy_documents":
                self._send_jsonrpc_error(
                    req_id, -32602,
                    f"Unknown tool: {name}. Available tools: query_policy_documents"
                )
                return

            question = arguments.get("question", "") if isinstance(arguments, dict) else ""
            result = query_policy_documents(question)
            self._send_jsonrpc_result(req_id, result)

        else:
            self._send_jsonrpc_error(req_id, -32601, "Method not found")

    def _send_jsonrpc_result(self, req_id, result):
        response = {"jsonrpc": "2.0", "id": req_id, "result": result}
        self._send_response(response)

    def _send_jsonrpc_error(self, req_id, code, message):
        error = {"code": code, "message": message}
        response = {"jsonrpc": "2.0", "id": req_id, "error": error}
        self._send_response(response)

    def _send_response(self, response):
        data = json.dumps(response).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format, *args):
        print(f"[mcp_server] {args[0]} {args[1]}")


def main():
    parser = argparse.ArgumentParser(description="UC-MCP Plain HTTP MCP Server")
    parser.add_argument("--port", type=int, default=8765,
                        help="Port to listen on (default: 8765)")
    args = parser.parse_args()

    rag_db = os.path.join(os.path.dirname(__file__), "../uc-rag/chroma_db")
    stub_db = os.path.join(os.path.dirname(__file__), "../uc-rag/stub_chroma_db")
    if not os.path.exists(rag_db) and not os.path.exists(stub_db):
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

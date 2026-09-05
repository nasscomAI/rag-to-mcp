"""
UC-MCP — mcp_server.py
Plain HTTP MCP Server

Protocol: JSON-RPC 2.0 over HTTP POST
No external dependencies beyond Python stdlib.

Methods:
  tools/list  — return the tool definition for query_policy_documents
  tools/call  — execute query_policy_documents, return JSON-RPC response
"""

import argparse
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

# Import RAG — uses stub by default, swap to rag_server once yours works
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../uc-rag"))
try:
    import rag_server
    from rag_server import query as rag_query

    print("[mcp_server] Using participant rag_server.py")
except (ImportError, NotImplementedError):
    from stub_rag import query as rag_query

    import rag_server

    print("[mcp_server] Using stub_rag.py (fallback)")

from llm_adapter import call_llm

STUB_DB_PATH = os.path.join(os.path.dirname(__file__), "../uc-rag/stub_chroma_db")
PARTICIPANT_DB_PATH = os.path.join(os.path.dirname(__file__), "../uc-rag/chroma_db")

TOOL_DEFINITION = {
    "name": "query_policy_documents",
    "description": (
        "Answers questions about CMC HR Leave Policy, IT Acceptable Use Policy, "
        "and Finance Reimbursement Policy ONLY. Returns cited answers grounded in "
        "retrieved document chunks. Questions outside these three documents return "
        "the refusal template — do not send budget forecasts, procurement, or "
        "general policy questions to this tool."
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


def _ensure_rag_index() -> None:
    """Point rag_server at the participant or stub ChromaDB index."""
    rag_server._collection = None
    if os.path.exists(PARTICIPANT_DB_PATH):
        rag_server.get_collection(PARTICIPANT_DB_PATH)
    elif os.path.exists(STUB_DB_PATH):
        rag_server.get_collection(STUB_DB_PATH)


def _format_answer(result: dict) -> str:
    answer = result.get("answer", "")
    chunks = result.get("cited_chunks", [])
    if not chunks:
        return answer

    sources = "\n".join(
        f"  [{chunk['doc_name']}, chunk {chunk['chunk_index']}] "
        f"score={chunk['score']}"
        for chunk in chunks
    )
    return f"{answer}\n\nSources:\n{sources}"


def _mcp_response(text: str, is_error: bool) -> dict:
    return {
        "content": [{"type": "text", "text": text}],
        "isError": is_error,
    }


def query_policy_documents(question: str) -> dict:
    """
    Call the RAG server with the question.
    Return MCP content format: {"content": [...], "isError": bool}
    """
    if question is None or not str(question).strip():
        return _mcp_response(
            "Validation error: question is required and must be a non-empty string.",
            True,
        )

    try:
        _ensure_rag_index()
        result = rag_query(str(question).strip(), llm_call=call_llm)
    except Exception as exc:
        return _mcp_response(f"RAG server error: {exc}", True)

    text = _format_answer(result)
    return _mcp_response(text, bool(result.get("refused")))


class MCPHandler(BaseHTTPRequestHandler):
    """HTTP request handler implementing JSON-RPC 2.0."""

    def _send_jsonrpc(self, body: dict) -> None:
        data = json.dumps(body).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _jsonrpc_error(self, req_id, code: int, message: str) -> None:
        self._send_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": code, "message": message},
            }
        )

    def _jsonrpc_result(self, req_id, result: dict) -> None:
        self._send_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": result,
            }
        )

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length)
            request = json.loads(raw.decode("utf-8"))
        except (ValueError, json.JSONDecodeError, UnicodeDecodeError):
            self._jsonrpc_error(None, -32700, "Parse error")
            return

        req_id = request.get("id")
        method = request.get("method")

        if method == "tools/list":
            self._jsonrpc_result(req_id, {"tools": [TOOL_DEFINITION]})
            return

        if method == "tools/call":
            params = request.get("params") or {}
            tool_name = params.get("name")
            arguments = params.get("arguments") or {}

            if tool_name != "query_policy_documents":
                self._jsonrpc_result(
                    req_id,
                    _mcp_response(f"Unknown tool: {tool_name}", True),
                )
                return

            self._jsonrpc_result(
                req_id,
                query_policy_documents(arguments.get("question")),
            )
            return

        self._jsonrpc_error(req_id, -32601, "Method not found")

    def log_message(self, format, *args):
        print(f"[mcp_server] {args[0]} {args[1]}")


def _warmup_rag() -> None:
    """Load the ChromaDB index and embedder before accepting requests."""
    if not os.path.exists(STUB_DB_PATH) and not os.path.exists(PARTICIPANT_DB_PATH):
        return
    try:
        _ensure_rag_index()
        rag_server.get_embedder()
        print("[mcp_server] RAG index ready")
    except Exception as exc:
        print(f"[mcp_server] WARNING: RAG warmup failed: {exc}")


def main():
    parser = argparse.ArgumentParser(description="UC-MCP Plain HTTP MCP Server")
    parser.add_argument(
        "--port",
        type=int,
        default=8765,
        help="Port to listen on (default: 8765)",
    )
    args = parser.parse_args()

    if not os.path.exists(STUB_DB_PATH) and not os.path.exists(PARTICIPANT_DB_PATH):
        print("[mcp_server] WARNING: RAG index not found.")
        print("[mcp_server] Run first: python3 ../uc-rag/stub_rag.py --build-index")
        print("[mcp_server] Starting anyway — queries will fail until index is built.")
    else:
        _warmup_rag()

    server = HTTPServer(("localhost", args.port), MCPHandler)
    print(f"[mcp_server] MCP server running on http://localhost:{args.port}")
    print(f"[mcp_server] Test with: python3 test_client.py --port {args.port}")
    print("[mcp_server] Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[mcp_server] Stopped.")


if __name__ == "__main__":
    main()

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
        "Answers questions about the CMC HR Leave Policy, IT Acceptable Use Policy, "
        "and Finance Reimbursement Policy only. Returns answers grounded in the "
        "retrieved policy chunks and cites the source document and chunk. Questions "
        "outside these three documents return a refusal response."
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
    if not isinstance(question, str) or not question.strip():
        return {
            "content": [
                {"type": "text", "text": "Invalid input: question must be a non-empty string."}
            ],
            "isError": True,
        }

    try:
        result = rag_query(question, llm_call=call_llm)
    except Exception as exc:
        return {
            "content": [{"type": "text", "text": f"Error: {exc}"}],
            "isError": True,
        }

    if result.get("refused"):
        refusal_text = result.get("answer") or "Question is outside the supported policy scope."
        return {
            "content": [{"type": "text", "text": refusal_text}],
            "isError": True,
        }

    answer = result.get("answer", "")
    cited_chunks = result.get("cited_chunks", [])

    if cited_chunks:
        citations = "\n".join(
            f"- {chunk['doc_name']} :: chunk {chunk['chunk_index']} (score {chunk['score']})"
            for chunk in cited_chunks
        )
        text = f"{answer}\n\nCited chunks:\n{citations}"
    else:
        text = answer

    return {
        "content": [{"type": "text", "text": text}],
        "isError": False,
    }


# ── SKILL: serve_mcp ─────────────────────────────────────────────────────────
class MCPHandler(BaseHTTPRequestHandler):
    """
    HTTP request handler implementing JSON-RPC 2.0.
    Handles POST requests to / with JSON-RPC body.
    """

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body_bytes = self.rfile.read(length) if length else b""

        try:
            payload = json.loads(body_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            response = self._jsonrpc_error(None, -32700, "Parse error")
            self._send_jsonrpc(response)
            return

        if not isinstance(payload, dict):
            response = self._jsonrpc_error(None, -32700, "Parse error")
            self._send_jsonrpc(response)
            return

        req_id = payload.get("id")
        if payload.get("jsonrpc") != "2.0":
            response = self._jsonrpc_error(req_id, -32600, "Invalid Request")
            self._send_jsonrpc(response)
            return

        method = payload.get("method")
        if method == "tools/list":
            response = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"tools": [TOOL_DEFINITION]},
            }
            self._send_jsonrpc(response)
            return

        if method == "tools/call":
            params = payload.get("params", {})
            if not isinstance(params, dict):
                response = self._jsonrpc_error(req_id, -32600, "Invalid Request")
                self._send_jsonrpc(response)
                return

            name = params.get("name")
            if name != "query_policy_documents":
                response = self._jsonrpc_error(req_id, -32601, "Method not found")
                self._send_jsonrpc(response)
                return

            arguments = params.get("arguments", {})
            if not isinstance(arguments, dict):
                response = self._jsonrpc_error(req_id, -32600, "Invalid Request")
                self._send_jsonrpc(response)
                return

            question = arguments.get("question")
            result = query_policy_documents(question)
            response = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": result,
            }
            self._send_jsonrpc(response)
            return

        response = self._jsonrpc_error(req_id, -32601, "Method not found")
        self._send_jsonrpc(response)

    def _jsonrpc_error(self, req_id, code: int, message: str) -> dict:
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}

    def _send_jsonrpc(self, payload: dict):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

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

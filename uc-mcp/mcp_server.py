"""
UC-MCP — mcp_server.py (participant implementation)

A plain-HTTP JSON-RPC 2.0 MCP server that exposes the UC-RAG server as a single
tool, query_policy_documents. The tool DESCRIPTION is the enforcement: it states
the exact document scope and what it refuses, so an agent will not call it for
out-of-scope questions.

Methods:
  tools/list  -> returns the tool definition
  tools/call  -> runs query_policy_documents, returns MCP content
  anything else -> JSON-RPC error -32601 (Method not found)

All JSON-RPC responses (including application errors) return HTTP 200; only
transport-level problems use HTTP 4xx/5xx.

Run:   python mcp_server.py --port 8765
Test:  python test_client.py --port 8765 --run-all
"""

import json
import argparse
import sys
import os
from http.server import HTTPServer, BaseHTTPRequestHandler

# Import RAG — prefer participant rag_server, fall back to stub
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../uc-rag"))
try:
    from rag_server import query as rag_query
    print("[mcp_server] Using participant rag_server.py")
except (ImportError, NotImplementedError):
    from stub_rag import query as rag_query
    print("[mcp_server] Using stub_rag.py (fallback)")

from llm_adapter import call_llm


# ── TOOL DEFINITION (the description IS the enforcement) ──────────────────────
TOOL_DEFINITION = {
    "name": "query_policy_documents",
    "description": (
        "Answers questions about CMC (City Municipal Corporation) policies ONLY, "
        "drawn from three documents: the HR Leave Policy, the IT Acceptable Use "
        "Policy, and the Finance Reimbursement Policy. Returns answers grounded in "
        "retrieved document chunks with source citations. Any question outside "
        "these three policies (e.g. budgets, forecasts, payroll, general advice) "
        "returns a refusal — do not call this tool for those."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "question": {
                "type": "string",
                "description": "A policy question about CMC HR, IT, or Finance policy.",
                "minLength": 1,
            }
        },
        "required": ["question"],
    },
}


# ── SKILL: query_policy_documents ────────────────────────────────────────────
def query_policy_documents(question: str) -> dict:
    """
    Call the RAG server and format the result as MCP content.
    Returns {"content": [{"type": "text", "text": ...}], "isError": bool}.
    """
    if not isinstance(question, str) or not question.strip():
        return {"content": [{"type": "text",
                "text": "Invalid input: 'question' must be a non-empty string."}],
                "isError": True}
    try:
        result = rag_query(question, llm_call=call_llm)
    except Exception as e:
        return {"content": [{"type": "text", "text": f"RAG error: {e}"}],
                "isError": True}

    if result.get("refused"):
        return {"content": [{"type": "text", "text": result["answer"]}],
                "isError": True}

    text = result["answer"]
    cited = result.get("cited_chunks", [])
    if cited:
        text += "\n\nSources: " + ", ".join(
            f"{c['doc_name']}#chunk_{c['chunk_index']}" for c in cited)
    return {"content": [{"type": "text", "text": text}], "isError": False}


# ── SKILL: serve_mcp (JSON-RPC handler) ──────────────────────────────────────
class MCPHandler(BaseHTTPRequestHandler):

    def _send(self, payload: dict, http_status: int = 200):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(http_status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    @staticmethod
    def _error(req_id, code, message):
        return {"jsonrpc": "2.0", "id": req_id,
                "error": {"code": code, "message": message}}

    def do_POST(self):
        # Parse request body
        try:
            length = int(self.headers.get("Content-Length", 0))
            request = json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            self._send(self._error(None, -32700, "Parse error"))
            return

        req_id = request.get("id")
        method = request.get("method", "")
        params = request.get("params", {}) or {}

        if method == "tools/list":
            self._send({"jsonrpc": "2.0", "id": req_id,
                        "result": {"tools": [TOOL_DEFINITION]}})

        elif method == "tools/call":
            name = params.get("name")
            if name != TOOL_DEFINITION["name"]:
                self._send(self._error(req_id, -32602,
                           f"Unknown tool: {name}"))
                return
            question = (params.get("arguments") or {}).get("question", "")
            result = query_policy_documents(question)
            self._send({"jsonrpc": "2.0", "id": req_id, "result": result})

        else:
            self._send(self._error(req_id, -32601, "Method not found"))

    def log_message(self, fmt, *args):
        print(f"[mcp_server] {args[0]} {args[1]}")


# ── MAIN ─────────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="UC-MCP Plain HTTP MCP Server")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()

    db_path = os.path.join(os.path.dirname(__file__), "../uc-rag/chroma_db")
    if not os.path.exists(db_path):
        print("[mcp_server] WARNING: RAG index not found.")
        print("[mcp_server] Run first: python ../uc-rag/rag_server.py --build-index")

    server = HTTPServer(("localhost", args.port), MCPHandler)
    print(f"[mcp_server] MCP server running on http://localhost:{args.port}")
    print(f"[mcp_server] Test with: python test_client.py --port {args.port}")
    print(f"[mcp_server] Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[mcp_server] Stopped.")


if __name__ == "__main__":
    main()

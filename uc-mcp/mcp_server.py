"""
UC-MCP — mcp_server.py
Plain HTTP MCP Server — Implementation

Run with: python3 mcp_server.py --port 8765
Test with: python3 test_client.py --port 8765

Protocol: JSON-RPC 2.0 over HTTP POST
No external dependencies beyond Python stdlib.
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

# Import LLM adapter
from llm_adapter import call_llm


# ── TOOL DEFINITION ──────────────────────────────────────────────────────────
# This is what the agent reads to decide when to call your tool.
# The description IS the enforcement — make it specific.
TOOL_DEFINITION = {
    "name": "query_policy_documents",
    "description": (
        "Answers questions about CMC HR Leave Policy, IT Acceptable Use Policy, "
        "and Finance Reimbursement Policy ONLY. Returns cited answers grounded in "
        "retrieved document chunks. Returns a refusal for questions outside these "
        "three documents. Do not send budget, procurement, or general policy "
        "questions to this tool."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "question": {
                "type": "string",
                "description": "The policy question to answer",
                "minLength": 1,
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
            "content": [{"type": "text", "text": f"[ERROR] RAG server call failed: {str(e)}"}],
            "isError": True,
        }

    if result.get("refused", False):
        return {
            "content": [{"type": "text", "text": result["answer"]}],
            "isError": True,
        }

    # Build cited sources text
    sources = ""
    if result.get("cited_chunks"):
        source_lines = []
        for c in result["cited_chunks"]:
            source_lines.append(f"  [{c['doc_name']}, chunk {c['chunk_index']}] score={c['score']}")
        sources = "\n\nSources:\n" + "\n".join(source_lines)

    return {
        "content": [{"type": "text", "text": result["answer"] + sources}],
        "isError": False,
    }


# ── SKILL: serve_mcp ─────────────────────────────────────────────────────────
class MCPHandler(BaseHTTPRequestHandler):
    """
    HTTP request handler implementing JSON-RPC 2.0.
    Handles POST requests to / with JSON-RPC body.

    - tools/list  → return TOOL_DEFINITION
    - tools/call  → call query_policy_documents, return result
    - unknown methods → JSON-RPC error -32601
    - malformed JSON → JSON-RPC error -32700
    - missing params → JSON-RPC error -32602
    All responses return HTTP 200.
    """

    def _send_json_rpc(self, response: dict):
        """Send a JSON-RPC response with HTTP 200."""
        body = json.dumps(response, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        # Read request body
        try:
            content_length = int(self.headers.get("Content-Length", 0))
            raw_body = self.rfile.read(content_length)
        except Exception:
            self._send_json_rpc({
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "Parse error"},
            })
            return

        # Parse JSON
        try:
            request = json.loads(raw_body.decode("utf-8"))
        except Exception:
            self._send_json_rpc({
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "Parse error"},
            })
            return

        req_id = request.get("id")
        method = request.get("method")
        params = request.get("params", {})

        # Dispatch on method
        if method == "tools/list":
            response = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"tools": [TOOL_DEFINITION]},
            }
        elif method == "tools/call":
            # Validate params
            if not isinstance(params, dict):
                response = {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32602, "message": "Invalid params: expected object"},
                }
            elif params.get("name") != "query_policy_documents":
                response = {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32602, "message": f"Unknown tool: {params.get('name')}"},
                }
            else:
                args = params.get("arguments", {})
                question = args.get("question")
                if not question or not isinstance(question, str) or not question.strip():
                    response = {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "error": {"code": -32602, "message": "Invalid params: 'question' must be a non-empty string"},
                    }
                else:
                    result = query_policy_documents(question)
                    response = {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": result,
                    }
        else:
            response = {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"Method not found: {method}"},
            }

        self._send_json_rpc(response)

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

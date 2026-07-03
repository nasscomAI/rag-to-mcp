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
    try:
        # Fall back to ML-based stub (requires sentence-transformers + chromadb)
        from stub_rag import query as rag_query
        print("[mcp_server] Using stub_rag.py (ML-based fallback)")
    except (ImportError, OSError) as e:
        # Final fallback: pure-Python TF-IDF stub (no torch/onnxruntime needed)
        sys.path.insert(0, os.path.dirname(__file__))
        from stub_rag_simple import query as rag_query
        print("[mcp_server] Using stub_rag_simple.py (pure-Python fallback)")
        print(f"[mcp_server] Note: ML stub unavailable ({type(e).__name__}: {e})")


# Import LLM adapter
from llm_adapter import call_llm


# ── TOOL DEFINITION ──────────────────────────────────────────────────────────
# This is what the agent reads to decide when to call your tool.
# The description IS the enforcement — make it specific.
TOOL_DEFINITION = {
    "name": "query_policy_documents",
    "description": (
        "Answers questions about CMC HR Leave Policy, IT Acceptable Use Policy, "
        "and Finance Reimbursement Policy only. Returns cited answers grounded in "
        "retrieved document chunks. Returns a refusal for questions outside these "
        "three documents — do not call this tool for questions about budgets, "
        "forecasts, or any topic not covered by the three named CMC policy documents."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "question": {
                "type": "string",
                "description": "The policy question to answer (non-empty string)",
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
    except Exception as exc:
        return {
            "content": [{"type": "text", "text": f"[ERROR] RAG server error: {exc}"}],
            "isError": True,
        }

    if result.get("refused"):
        return {
            "content": [{"type": "text", "text": result["answer"]}],
            "isError": True,
        }

    # Build answer text with cited sources
    answer = result["answer"]
    cited = result.get("cited_chunks", [])
    if cited:
        sources_text = "\n\nSources:\n" + "\n".join(
            f"  [{c['doc_name']}, chunk {c['chunk_index']}] score={c['score']}"
            for c in cited
        )
        full_text = answer + sources_text
    else:
        full_text = answer

    return {
        "content": [{"type": "text", "text": full_text}],
        "isError": False,
    }


# ── SKILL: serve_mcp ─────────────────────────────────────────────────────────
class MCPHandler(BaseHTTPRequestHandler):
    """
    HTTP request handler implementing JSON-RPC 2.0.
    Handles POST requests to / with JSON-RPC body.

    Methods handled:
    - tools/list  → return TOOL_DEFINITION
    - tools/call  → call query_policy_documents, return result
    - unknown methods → JSON-RPC error -32601
    """

    def _send_json_rpc(self, body: dict):
        """Write a JSON-RPC response — always HTTP 200."""
        raw = json.dumps(body).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        """Dispatch JSON-RPC 2.0 methods over HTTP POST."""
        # ── Read body ────────────────────────────────────────────────────────
        length = int(self.headers.get("Content-Length", 0))
        raw_body = self.rfile.read(length)

        # ── Parse JSON ───────────────────────────────────────────────────────
        try:
            req = json.loads(raw_body.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            self._send_json_rpc({
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            })
            return

        req_id = req.get("id")
        method = req.get("method", "")
        params = req.get("params", {})

        print(f"[mcp_server] {method} id={req_id}")

        # ── Dispatch ─────────────────────────────────────────────────────────
        if method == "tools/list":
            self._send_json_rpc({
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"tools": [TOOL_DEFINITION]},
            })

        elif method == "tools/call":
            tool_name = params.get("name", "")
            arguments  = params.get("arguments", {})

            if tool_name != "query_policy_documents":
                self._send_json_rpc({
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {
                        "code": -32602,
                        "message": f"Invalid params: unknown tool '{tool_name}'",
                    },
                })
                return

            question = arguments.get("question", "").strip()
            if not question:
                self._send_json_rpc({
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {
                        "code": -32602,
                        "message": "Invalid params: 'question' must be a non-empty string",
                    },
                })
                return

            result = query_policy_documents(question)
            self._send_json_rpc({
                "jsonrpc": "2.0",
                "id": req_id,
                "result": result,
            })

        else:
            self._send_json_rpc({
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"Method not found: '{method}'"},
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

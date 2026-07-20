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

# Windows consoles default to cp1252, which cannot print the box-drawing
# characters that show up when llm_adapter echoes an unconfigured prompt.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# Import RAG — uses stub by default, swap to rag_server once yours works
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../uc-rag"))
try:
    # Try participant's rag_server first
    from rag_server import query as rag_query, get_embedder as _rag_get_embedder, DEFAULT_DB_PATH as _RAG_DB_PATH
    print("[mcp_server] Using participant rag_server.py")
except (ImportError, NotImplementedError):
    # Fall back to stub
    from stub_rag import query as rag_query, get_embedder as _rag_get_embedder, DB_PATH as _RAG_DB_PATH
    print("[mcp_server] Using stub_rag.py (fallback)")

# Import LLM adapter
from llm_adapter import call_llm


# ── TOOL DEFINITION ──────────────────────────────────────────────────────────
# This is what the agent reads to decide when to call your tool.
# The description IS the enforcement — make it specific.
TOOL_DEFINITION = {
    "name": "query_policy_documents",
    "description": (
        "Answers employee questions about exactly three City Municipal "
        "Corporation (CMC) policy documents: the HR Leave Policy "
        "(HR-POL-001), the IT Acceptable Use Policy (IT-POL-003), and the "
        "Finance Expense Reimbursement Policy (FIN-POL-007). Every answer "
        "is grounded in retrieved chunks from these documents and cites "
        "the source document name and chunk index. "
        "Do NOT call this tool for questions outside these three documents "
        "— for example budget forecasts, staffing plans, procurement, "
        "public works, or any topic not covered by HR leave, IT acceptable "
        "use, or finance reimbursement rules. Out-of-scope questions "
        "return an error result with isError: true and a refusal message; "
        "they are not answered from general knowledge."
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
            "content": [{"type": "text", "text": f"[query_policy_documents error] {e}"}],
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

    def _send_jsonrpc(self, req_id, result=None, error=None):
        """Write a JSON-RPC 2.0 response body. Always HTTP 200 — errors are
        expressed inside the JSON-RPC envelope, not the HTTP status line."""
        body = {"jsonrpc": "2.0", "id": req_id}
        if error is not None:
            body["error"] = error
        else:
            body["result"] = result
        payload = json.dumps(body).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_POST(self):
        req_id = None
        try:
            length = int(self.headers.get("Content-Length", 0))
            raw_body = self.rfile.read(length) if length else b""
            try:
                payload = json.loads(raw_body.decode("utf-8")) if raw_body else {}
            except (json.JSONDecodeError, UnicodeDecodeError):
                self._send_jsonrpc(None, error={"code": -32700, "message": "Parse error: invalid JSON"})
                return

            req_id = payload.get("id")
            method = payload.get("method")
            params = payload.get("params") or {}

            if method == "tools/list":
                self._send_jsonrpc(req_id, result={"tools": [TOOL_DEFINITION]})
                return

            if method == "tools/call":
                name = params.get("name")
                if name != TOOL_DEFINITION["name"]:
                    self._send_jsonrpc(
                        req_id,
                        error={"code": -32602, "message": f"Invalid params: unknown tool '{name}'"},
                    )
                    return

                arguments = params.get("arguments") or {}
                question = arguments.get("question")
                if not isinstance(question, str) or not question.strip():
                    self._send_jsonrpc(
                        req_id,
                        error={"code": -32602,
                               "message": "Invalid params: 'question' must be a non-empty string"},
                    )
                    return

                result = query_policy_documents(question)
                self._send_jsonrpc(req_id, result=result)
                return

            self._send_jsonrpc(
                req_id, error={"code": -32601, "message": f"Method not found: {method}"}
            )

        except Exception as e:
            # Defensive: a bug here must still produce a valid HTTP 200
            # JSON-RPC response, never an HTTP 500 from BaseHTTPRequestHandler.
            self._send_jsonrpc(req_id, error={"code": -32603, "message": f"Internal error: {e}"})

    def log_message(self, format, *args):
        # Suppress default HTTP logging — use print for clarity
        print(f"[mcp_server] {args[0]} {args[1]}")


# ── MAIN ─────────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="UC-MCP Plain HTTP MCP Server")
    parser.add_argument("--port", type=int, default=8765,
                        help="Port to listen on (default: 8765)")
    args = parser.parse_args()

    # Verify RAG index exists (checks whichever backend was actually imported above)
    if not os.path.exists(_RAG_DB_PATH):
        print(f"[mcp_server] WARNING: RAG index not found at {_RAG_DB_PATH}.")
        print("[mcp_server] Run first: python3 ../uc-rag/rag_server.py --build-index")
        print("[mcp_server] Starting anyway — queries will fail until index is built.")

    # Pre-load the embedder before accepting requests. The embedder is a
    # multi-second cold load; without this, the *first* tools/call blocks
    # long enough to blow past a typical client-side timeout (e.g.
    # test_client.py's 10s) even though the server is working correctly.
    print("[mcp_server] Pre-loading embedder...")
    _rag_get_embedder()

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

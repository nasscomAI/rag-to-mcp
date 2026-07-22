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
    RAG_DB_PATH = os.path.join(os.path.dirname(__file__), "../uc-rag/chroma_db")
    print("[mcp_server] Using participant rag_server.py")
except (ImportError, NotImplementedError):
    # Fall back to stub
    from stub_rag import query as rag_query
    RAG_DB_PATH = os.path.join(os.path.dirname(__file__), "../uc-rag/stub_chroma_db")
    print("[mcp_server] Using stub_rag.py (fallback)")

# Import LLM adapter
from llm_adapter import call_llm


# ── TOOL DEFINITION ──────────────────────────────────────────────────────────
# This is what the agent reads to decide when to call your tool.
# The description IS the enforcement — make it specific.
TOOL_DEFINITION = {
    "name": "query_policy_documents",
    "description": (
        "Answers questions about three City Municipal Corporation (CMC) "
        "policy documents only: the HR Leave Policy (leave entitlements, "
        "leave without pay, maternity/paternity leave, holidays), the IT "
        "Acceptable Use Policy (corporate devices, BYOD/personal devices, "
        "passwords, data handling), and the Finance Reimbursement Policy "
        "(travel, work-from-home equipment allowance, training, mobile/"
        "internet reimbursement). Every answer is grounded in and cites the "
        "specific retrieved document chunk(s) it is based on — it never "
        "answers from general knowledge. For any question outside these "
        "three documents (e.g. budget forecasts, org structure, project "
        "timelines, anything not an HR/IT/Finance policy question), it "
        "returns an explicit refusal (isError: true) rather than guessing — "
        "do not call this tool for questions unrelated to these three "
        "policies."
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
    - Missing/empty question → isError: True, no RAG call made
    - If RAG refuses (no chunks above threshold) → isError: True
    - If RAG raises exception → isError: True with error message
    """
    if not question or not question.strip():
        return {
            "content": [{
                "type": "text",
                "text": "Missing required field 'question': provide a non-empty policy question.",
            }],
            "isError": True,
        }

    try:
        result = rag_query(question, llm_call=call_llm)
    except Exception as e:
        return {
            "content": [{
                "type": "text",
                "text": f"Failed to query policy documents: {e}",
            }],
            "isError": True,
        }

    if result.get("refused"):
        return {
            "content": [{"type": "text", "text": result["answer"]}],
            "isError": True,
        }

    text = result["answer"]
    cited = result.get("cited_chunks") or []
    if cited:
        sources = ", ".join(
            f"{c['doc_name']}::chunk_{c['chunk_index']}" for c in cited
        )
        text = f"{text}\n\nSources: {sources}"

    return {
        "content": [{"type": "text", "text": text}],
        "isError": False,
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

    def _send_json(self, payload: dict, status: int = 200):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _rpc_error(self, req_id, code: int, message: str):
        self._send_json({
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": code, "message": message},
        })

    def _rpc_result(self, req_id, result: dict):
        self._send_json({
            "jsonrpc": "2.0",
            "id": req_id,
            "result": result,
        })

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        raw_body = self.rfile.read(length) if length else b""

        try:
            request = json.loads(raw_body.decode("utf-8")) if raw_body else {}
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._rpc_error(None, -32700, "Parse error")
            return

        req_id = request.get("id")
        method = request.get("method")
        params = request.get("params") or {}

        if method == "tools/list":
            self._rpc_result(req_id, {"tools": [TOOL_DEFINITION]})
            return

        if method == "tools/call":
            name = params.get("name")
            if name != TOOL_DEFINITION["name"]:
                self._rpc_error(req_id, -32602, f"Invalid params: unknown tool '{name}'")
                return
            question = (params.get("arguments") or {}).get("question", "")
            result = query_policy_documents(question)
            self._rpc_result(req_id, result)
            return

        self._rpc_error(req_id, -32601, f"Method not found: {method}")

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
    if not os.path.exists(RAG_DB_PATH):
        print(f"[mcp_server] WARNING: RAG index not found at {RAG_DB_PATH}.")
        print("[mcp_server] Run first: python3 ../uc-rag/rag_server.py --build-index")
        print("[mcp_server] Starting anyway — queries will fail until index is built.")
    else:
        # Warm up the embedder/vector-store connection before accepting
        # requests. Loading torch + sentence-transformers + the model
        # weights on first use can take well over test_client.py's fixed
        # 10s request timeout, aborting the very first tools/call. Paying
        # that cold-start cost here means every real request is fast.
        print("[mcp_server] Warming up RAG pipeline (loading embedder)...")
        try:
            rag_query("__warmup__", llm_call=None)
            print("[mcp_server] RAG pipeline ready.")
        except Exception as e:
            print(f"[mcp_server] WARNING: warmup query failed: {e}")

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

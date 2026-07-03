"""
UC-MCP — mcp_server.py
Plain HTTP MCP Server

Protocol: JSON-RPC 2.0 over HTTP POST
No external dependencies beyond Python stdlib.

Methods implemented:
  tools/list  — return the tool definition for query_policy_documents
  tools/call  — execute query_policy_documents, return JSON-RPC response

Run with: python3 mcp_server.py --port 8765
Test with: python3 test_client.py --port 8765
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
    _rag_retrieve = None  # rag_server exposes only the query() interface
    print("[mcp_server] Using participant rag_server.py")
except (ImportError, NotImplementedError):
    # Fall back to stub — import retrieve_and_answer directly so we can
    # pass an explicit threshold and avoid relying on the cached default
    from stub_rag import query as rag_query
    try:
        from stub_rag import retrieve_and_answer as _rag_retrieve
    except ImportError:
        _rag_retrieve = None
    print("[mcp_server] Using stub_rag.py (fallback)")

# Similarity threshold: distance_threshold = (1 - RAG_THRESHOLD) * 2
# 0.25 → distance_threshold 1.5, passes in-scope questions (dist ≈ 1.2–1.3)
# while refusing out-of-scope (budget forecast dist ≈ 1.65)
RAG_THRESHOLD = 0.25

# Import LLM adapter
from llm_adapter import call_llm


# ── TOOL DEFINITION ──────────────────────────────────────────────────────────
# This is what the agent reads to decide when to call your tool.
# The description IS the enforcement — make it specific.
TOOL_DEFINITION = {
    "name": "query_policy_documents",
    "description": (
        "Answers questions about CMC HR Leave Policy, IT Acceptable Use "
        "Policy, and Finance Reimbursement Policy only. Returns cited "
        "answers grounded in retrieved document chunks from these three "
        "policy documents. Returns a structured refusal for questions "
        "outside these three documents — do not call this tool for topics "
        "such as budget forecasts, payroll, procurement, or any subject "
        "not covered by CMC HR, IT, or Finance reimbursement policy."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "question": {
                "type": "string",
                "description": (
                    "The policy question to answer. Must be a non-empty "
                    "string relating to CMC HR Leave Policy, IT Acceptable "
                    "Use Policy, or Finance Reimbursement Policy."
                ),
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
    # Validate question is non-empty
    if not question or not question.strip():
        return {
            "content": [{
                "type": "text",
                "text": "Invalid request: 'question' must be a non-empty string.",
            }],
            "isError": True,
        }

    try:
        if _rag_retrieve is not None:
            # Call retrieve_and_answer directly with explicit threshold
            result = _rag_retrieve(question, llm_call=call_llm, threshold=RAG_THRESHOLD)
        else:
            result = rag_query(question, llm_call=call_llm)
    except Exception as exc:
        return {
            "content": [{
                "type": "text",
                "text": f"RAG server error: {exc}",
            }],
            "isError": True,
        }

    if result.get("refused"):
        # Build a clear refusal that includes the answer text from the RAG server
        refusal_text = result.get("answer", "This question is not covered by the available policy documents.")
        return {
            "content": [{
                "type": "text",
                "text": refusal_text,
            }],
            "isError": True,
        }

    # Success — build answer with citations
    answer = result.get("answer", "")
    cited = result.get("cited_chunks", [])
    if cited:
        sources_lines = "\n".join(
            f"  • {c['doc_name']} (chunk {c['chunk_index']}, score {c['score']})"
            for c in cited
        )
        full_text = f"{answer}\n\nSources:\n{sources_lines}"
    else:
        full_text = answer

    return {
        "content": [{
            "type": "text",
            "text": full_text,
        }],
        "isError": False,
    }


# ── HELPERS ───────────────────────────────────────────────────────────────────
def _json_rpc_error(req_id, code: int, message: str) -> dict:
    """Build a JSON-RPC 2.0 error response."""
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {
            "code": code,
            "message": message,
        },
    }


def _json_rpc_result(req_id, result: dict) -> dict:
    """Build a JSON-RPC 2.0 success response."""
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "result": result,
    }


# ── SKILL: serve_mcp ─────────────────────────────────────────────────────────
class MCPHandler(BaseHTTPRequestHandler):
    """
    HTTP request handler implementing JSON-RPC 2.0.
    Handles POST requests to / with JSON-RPC body.

    Implements:
    - tools/list  → return TOOL_DEFINITION
    - tools/call  → call query_policy_documents, return result
    - unknown methods → JSON-RPC error -32601
    """

    def do_POST(self):
        # Read the request body
        content_length = int(self.headers.get("Content-Length", 0))
        raw_body = self.rfile.read(content_length)

        # Parse JSON — return parse error if malformed
        try:
            body = json.loads(raw_body.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            response = _json_rpc_error(None, -32700, f"Parse error: {exc}")
            self._send_json(response)
            return

        req_id = body.get("id")
        method = body.get("method", "")

        # Dispatch on JSON-RPC method
        if method == "tools/list":
            response = _json_rpc_result(req_id, {"tools": [TOOL_DEFINITION]})

        elif method == "tools/call":
            params = body.get("params", {})
            tool_name = params.get("name", "")
            arguments = params.get("arguments", {})

            if tool_name != "query_policy_documents":
                response = _json_rpc_error(
                    req_id, -32601,
                    f"Method not found: tool '{tool_name}' is not registered on this server."
                )
            else:
                question = arguments.get("question", "")
                tool_result = query_policy_documents(question)
                response = _json_rpc_result(req_id, tool_result)

        else:
            # Unknown JSON-RPC method
            response = _json_rpc_error(
                req_id, -32601,
                f"Method not found: '{method}' is not supported. "
                "Available methods: tools/list, tools/call."
            )

        self._send_json(response)

    def _send_json(self, payload: dict):
        """Serialize payload and write HTTP 200 response."""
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

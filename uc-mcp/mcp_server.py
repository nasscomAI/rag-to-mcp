"""
UC-MCP — mcp_server.py
Plain HTTP MCP Server

Built following agents.md enforcement rules and skills.md contracts:
1. Tool description explicitly states CMC document scope (HR, IT, Finance) and refusal behavior.
2. Refusals and errors return content with isError: True.
3. Implements JSON-RPC 2.0 methods: tools/list and tools/call.
4. Returns HTTP 200 for all JSON-RPC responses (including protocol/application errors).
"""

import argparse
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

# Import RAG query interface (prefer participant's rag_server, fallback to stub_rag)
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../uc-rag"))
try:
    from rag_server import query as rag_query
    print("[mcp_server] Using participant rag_server.py")
except (ImportError, NotImplementedError):
    from stub_rag import query as rag_query
    print("[mcp_server] Using stub_rag.py (fallback)")

# Import LLM adapter
from llm_adapter import call_llm

# ── TOOL DEFINITION (Enforcement Rule 1 & 2 & 3) ──────────────────────────────
TOOL_DEFINITION = {
    "name": "query_policy_documents",
    "description": (
        "Answers questions strictly regarding the CMC HR Leave Policy, IT Acceptable Use "
        "Policy, and Finance Reimbursement Policy only. Returns cited answers grounded in "
        "retrieved document chunks. Questions outside these three specific CMC policies "
        "(e.g., budget forecasts, performance reviews, or unlisted policies) are out of "
        "scope and will return an explicit refusal response."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "question": {
                "type": "string",
                "description": "The policy question to answer (must be non-empty string)",
            }
        },
        "required": ["question"],
    },
}


# ── SKILL 1: query_policy_documents (Enforcement Rule 4) ──────────────────────
def query_policy_documents(question: str) -> dict:
    """
    Executes a policy question query against the RAG engine.
    
    Returns MCP content format:
        {"content": [{"type": "text", "text": "..."}], "isError": bool}
    """
    if not question or not isinstance(question, str) or not question.strip():
        return {
            "content": [
                {
                    "type": "text",
                    "text": "Error: 'question' parameter must be a non-empty string.",
                }
            ],
            "isError": True,
        }

    try:
        result = rag_query(question.strip(), llm_call=call_llm)
        answer_text = result.get("answer", "No answer generated.")
        refused = result.get("refused", False)

        return {
            "content": [
                {
                    "type": "text",
                    "text": answer_text,
                }
            ],
            "isError": bool(refused),
        }
    except Exception as e:
        return {
            "content": [
                {
                    "type": "text",
                    "text": f"Error executing policy query: {str(e)}",
                }
            ],
            "isError": True,
        }


# ── SKILL 2: serve_mcp (Enforcement Rule 5) ──────────────────────────────────
class MCPHandler(BaseHTTPRequestHandler):
    """HTTP Request Handler implementing Model Context Protocol over JSON-RPC 2.0."""

    def _send_jsonrpc_response(self, response_dict: dict, status_code: int = 200):
        """Send a JSON-RPC 2.0 response payload with HTTP 200 status code."""
        body_bytes = json.dumps(response_dict).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body_bytes)))
        self.end_headers()
        self.wfile.write(body_bytes)

    def do_POST(self):
        """Handle incoming POST requests containing JSON-RPC 2.0 payloads."""
        content_length = int(self.headers.get("Content-Length", 0))
        raw_body = self.rfile.read(content_length).decode("utf-8")

        # Parse JSON-RPC request
        try:
            request_json = json.loads(raw_body)
        except Exception as e:
            # JSON-RPC Parse Error: -32700
            self._send_jsonrpc_response(
                {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {
                        "code": -32700,
                        "message": f"Parse error: {str(e)}",
                    },
                }
            )
            return

        req_id = request_json.get("id")
        method = request_json.get("method")
        params = request_json.get("params", {})

        # Handle Method 1: tools/list
        if method == "tools/list":
            self._send_jsonrpc_response(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "tools": [TOOL_DEFINITION]
                    },
                }
            )
            return

        # Handle Method 2: tools/call
        elif method == "tools/call":
            tool_name = params.get("name")
            arguments = params.get("arguments", {})

            if tool_name != "query_policy_documents" or not isinstance(arguments, dict):
                # JSON-RPC Invalid Params: -32602
                self._send_jsonrpc_response(
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "error": {
                            "code": -32602,
                            "message": f"Invalid parameters or unknown tool '{tool_name}'.",
                        },
                    }
                )
                return

            question = arguments.get("question", "")
            tool_result = query_policy_documents(question)

            self._send_jsonrpc_response(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": tool_result,
                }
            )
            return

        # Unknown method: JSON-RPC -32601
        else:
            self._send_jsonrpc_response(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {
                        "code": -32601,
                        "message": f"Method '{method}' not found.",
                    },
                }
            )
            return

    def log_message(self, format, *args):
        print(f"[mcp_server] {args[0]} {args[1]}")


# ── MAIN ─────────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="UC-MCP Plain HTTP MCP Server")
    parser.add_argument(
        "--port", type=int, default=8765, help="Port to listen on (default: 8765)"
    )
    args = parser.parse_args()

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

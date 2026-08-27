"""
UC-MCP — Expose Your RAG Server as an MCP Tool
mcp_server.py

Plain HTTP + JSON-RPC 2.0 MCP server, Python stdlib only (no Flask/FastAPI).
Exposes one tool: query_policy_documents.

Run:
    python3 mcp_server.py --port 8765
"""

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../uc-rag"))
import rag_server as stub_rag  # swap for `import rag_server as stub_rag` when ready


TOOL_NAME = "query_policy_documents"

TOOL_DESCRIPTION = (
    "Answers questions about CMC policy documents ONLY: the CMC HR Leave "
    "Policy, the CMC IT Acceptable Use Policy, and the CMC Finance "
    "Reimbursement Policy. Use this tool for questions about leave "
    "approval, leave balances, sick leave, IT/device/password rules, "
    "travel expense reimbursement, or per diem. Do NOT use this tool for "
    "questions outside these three documents (e.g. budget forecasts, "
    "sales figures, product questions, general knowledge) — those "
    "questions will receive a refusal response and waste a tool call."
)

INPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "question": {
            "type": "string",
            "minLength": 1,
            "description": (
                "A natural-language question about CMC HR Leave Policy, "
                "IT Acceptable Use Policy, or Finance Reimbursement Policy."
            ),
        }
    },
    "required": ["question"],
}

TOOLS = [
    {
        "name": TOOL_NAME,
        "description": TOOL_DESCRIPTION,
        "inputSchema": INPUT_SCHEMA,
    }
]

# JSON-RPC 2.0 standard error codes
JSONRPC_METHOD_NOT_FOUND = -32601
JSONRPC_INVALID_PARAMS = -32602
JSONRPC_INTERNAL_ERROR = -32603
JSONRPC_PARSE_ERROR = -32700


def _jsonrpc_result(request_id, result):
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _jsonrpc_error(request_id, code, message):
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {"code": code, "message": message},
    }


def _tool_error_content(message: str):
    """Standard shape for a failed tool call — never an empty content array."""
    return {
        "content": [{"type": "text", "text": message}],
        "isError": True,
    }


def handle_tools_list(request_id):
    return _jsonrpc_result(request_id, {"tools": TOOLS})


def handle_tools_call(request_id, params):
    if not isinstance(params, dict):
        return _jsonrpc_error(request_id, JSONRPC_INVALID_PARAMS, "params must be an object")

    name = params.get("name")
    arguments = params.get("arguments", {})

    if name != TOOL_NAME:
        return _jsonrpc_error(
            request_id,
            JSONRPC_METHOD_NOT_FOUND,
            f"Unknown tool: {name!r}. Available tools: {TOOL_NAME}",
        )

    question = arguments.get("question") if isinstance(arguments, dict) else None
    if not isinstance(question, str) or not question.strip():
        # Enforcement rule 3: inputSchema requires non-empty question string.
        # Application-level validation failure -> isError: true, NOT a JSON-RPC error,
        # since the method itself was found and called correctly.
        return _jsonrpc_result(
            request_id,
            _tool_error_content(
                "Invalid arguments: 'question' must be a non-empty string."
            ),
        )

    try:
        result = stub_rag.query(question)
    except Exception as e:
        return _jsonrpc_result(
            request_id,
            _tool_error_content(f"Internal error while querying policy documents: {e}"),
        )

    if result.get("refused"):
        return _jsonrpc_result(request_id, _tool_error_content(result["answer"]))

    answer_text = result["answer"]
    sources = result.get("sources", [])
    if not sources and "cited_chunks" in result:
        sources = [f"{c['doc_name']}::chunk_{c['chunk_index']}" for c in result["cited_chunks"]]
    if sources:
        answer_text += "\n\nSources: " + "; ".join(sources)

    return _jsonrpc_result(
        request_id,
        {
            "content": [{"type": "text", "text": answer_text}],
            "isError": False,
        },
    )


def dispatch(payload):
    """Route a parsed JSON-RPC request to the right handler."""
    request_id = payload.get("id") if isinstance(payload, dict) else None
    method = payload.get("method") if isinstance(payload, dict) else None
    params = payload.get("params") if isinstance(payload, dict) else None

    if method == "tools/list":
        return handle_tools_list(request_id)
    elif method == "tools/call":
        return handle_tools_call(request_id, params)
    else:
        return _jsonrpc_error(
            request_id, JSONRPC_METHOD_NOT_FOUND, f"Method not found: {method!r}"
        )


class MCPRequestHandler(BaseHTTPRequestHandler):
    def _send_json(self, status_code: int, payload: dict):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        content_length = int(self.headers.get("Content-Length", 0))
        raw_body = self.rfile.read(content_length) if content_length > 0 else b""

        try:
            payload = json.loads(raw_body.decode("utf-8")) if raw_body else {}
        except (json.JSONDecodeError, UnicodeDecodeError):
            # Malformed JSON -> transport-level problem, but per enforcement
            # rule 5 we still return JSON-RPC over HTTP 200 for the RPC
            # envelope; a totally unparseable body gets a JSON-RPC parse error.
            self._send_json(
                200, _jsonrpc_error(None, JSONRPC_PARSE_ERROR, "Invalid JSON")
            )
            return

        response = dispatch(payload)
        # Rule 5: all JSON-RPC responses (including application errors)
        # return HTTP 200. Only transport-level failures use 4xx/5xx.
        self._send_json(200, response)

    def do_GET(self):
        # Simple health check endpoint, not part of the JSON-RPC spec.
        if self.path == "/health":
            self._send_json(200, {"status": "ok", "tools": [t["name"] for t in TOOLS]})
        else:
            self._send_json(404, {"error": "Not found. POST JSON-RPC requests to /"})

    def log_message(self, format, *args):
        # Quieter default logging; comment out to restore default verbosity.
        print(f"[mcp_server] {self.address_string()} - {format % args}")


def serve_mcp(port: int = 8765):
    """Starts the HTTP server on the given port and serves forever."""
    server = ThreadingHTTPServer(("0.0.0.0", port), MCPRequestHandler)
    print(f"UC-MCP server listening on http://0.0.0.0:{port}")
    print(f"  Tool exposed: {TOOL_NAME}")
    print(f"  Health check: http://0.0.0.0:{port}/health")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down MCP server...")
        server.shutdown()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="UC-MCP Policy Documents MCP Server")
    parser.add_argument("--port", type=int, default=8765, help="Port to listen on (default 8765)")
    args = parser.parse_args()
    serve_mcp(args.port)
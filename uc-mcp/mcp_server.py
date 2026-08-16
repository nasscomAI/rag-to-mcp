import sys
import os
import json
import argparse
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../uc-rag"))
from rag_server import query as rag_query

try:
    from llm_adapter import call_llm
except ImportError:
    call_llm = None

class MCPRequestHandler(BaseHTTPRequestHandler):
    def _send_response(self, data, status_code=200):
        response_bytes = json.dumps(data).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(response_bytes)))
        self.end_headers()
        self.wfile.write(response_bytes)

    def do_POST(self):
        content_length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_length).decode("utf-8")

        try:
            req = json.loads(body)
        except json.JSONDecodeError:
            self._send_response({"jsonrpc": "2.0", "error": {"code": -32700, "message": "Parse error"}, "id": None})
            return

        req_id = req.get("id")
        method = req.get("method")
        params = req.get("params", {})

        if method == "tools/list":
            res = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "tools": [{
                        "name": "query_policy_documents",
                        "description": "Query CMC HR Leave Policy, IT Acceptable Use Policy, and Finance Reimbursement Policy. Questions outside these three documents will be refused.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "question": {"type": "string", "description": "The policy question to ask."}
                            },
                            "required": ["question"]
                        }
                    }]
                }
            }
            self._send_response(res)

        elif method == "tools/call":
            name = params.get("name")
            args = params.get("arguments", {})
            if name == "query_policy_documents":
                question = args.get("question")
                if not question:
                    # Missing arguments
                    self._send_response({
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "content": [{"type": "text", "text": "Missing 'question' argument"}],
                            "isError": True
                        }
                    })
                    return
                
                # Call RAG server
                result = rag_query(question, llm_call=call_llm)
                
                is_error = result.get("refused", False)
                content_text = result["answer"]
                
                res = {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{
                            "type": "text",
                            "text": content_text
                        }],
                        "isError": is_error
                    }
                }
                self._send_response(res)
            else:
                self._send_response({"jsonrpc": "2.0", "error": {"code": -32601, "message": "Method not found"}, "id": req_id})

        else:
            self._send_response({"jsonrpc": "2.0", "error": {"code": -32601, "message": "Method not found"}, "id": req_id})

def run_server(port):
    server_address = ('', port)
    httpd = HTTPServer(server_address, MCPRequestHandler)
    print(f"Starting MCP server on port {port}...")
    httpd.serve_forever()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="UC-MCP Server")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    run_server(args.port)

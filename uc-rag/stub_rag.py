"""
UC-RAG — stub_rag.py
Working RAG reference — delegates to rag_server.py implementation.

USE THIS IF:
- Your rag_server.py is not yet working
- You want to proceed to UC-MCP without finishing UC-RAG
- You want to compare your implementation against a reference

UC-MCP imports from this file by default.
"""

import argparse
import json
import os
import sys

# Re-use the participant implementation (single source of truth)
from rag_server import (
    REFUSAL_TEMPLATE,
    build_index,
    chunk_documents,
    query,
    retrieve_and_answer,
)

DOCS_DIR = os.path.join(os.path.dirname(__file__), "../data/policy-documents")
DB_PATH = os.path.join(os.path.dirname(__file__), "./stub_chroma_db")


def build_stub_index(docs_dir: str = DOCS_DIR, db_path: str = DB_PATH) -> None:
    """Build index at stub_chroma_db path."""
    build_index(docs_dir, db_path)


def main():
    parser = argparse.ArgumentParser(description="UC-RAG Stub — Working Reference Implementation")
    parser.add_argument("--build-index", action="store_true")
    parser.add_argument("--query", type=str)
    parser.add_argument("--docs-dir", type=str, default=DOCS_DIR)
    parser.add_argument("--json", action="store_true", help="Output as JSON")
    args = parser.parse_args()

    if args.build_index:
        print("[stub_rag] Building index...")
        build_stub_index(args.docs_dir, DB_PATH)

    if args.query:
        llm_call = None
        try:
            sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../uc-mcp"))
            from llm_adapter import call_llm
            llm_call = call_llm
        except Exception:
            print("[stub_rag] No LLM adapter found — returning retrieved chunks only.")

        import rag_server
        rag_server._collection = None
        rag_server.get_collection(DB_PATH)
        result = query(args.query, llm_call=llm_call)

        if args.json:
            print(json.dumps(result, indent=2))
        else:
            print(f"\nAnswer:\n{result['answer']}")
            if result["cited_chunks"]:
                print("\nSources:")
                for c in result["cited_chunks"]:
                    print(f"  [{c['doc_name']}, chunk {c['chunk_index']}] score={c['score']}")
            if result.get("refused"):
                print("\n[REFUSED — no chunks above threshold]")


if __name__ == "__main__":
    main()

# Development Notes

## Environment

- Use `.venv/bin/python` for this project. The local virtual environment uses Python 3.12 because the sentence-transformers/PyTorch stack does not provide a compatible wheel for the system Python 3.13.
- Required local packages: `sentence-transformers`, `chromadb`, and `google-generativeai`.
- Set `GEMINI_API_KEY` in the shell environment before running LLM-backed RAG queries. Do not store API keys in tracked files.

## Verification

```bash
.venv/bin/python uc-0a/classifier.py --input data/city-test-files/test_hyderabad.csv --output uc-0a/results_hyderabad.csv
cd uc-rag && ../.venv/bin/python rag_server.py --build-index
cd uc-mcp && ../.venv/bin/python mcp_server.py --port 8765
cd uc-mcp && ../.venv/bin/python test_client.py --port 8765 --run-all
```

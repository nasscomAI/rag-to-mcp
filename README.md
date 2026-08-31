# RAG-to-MCP: AI Engineering Implementation & Tool Integration

**Nasscom AI-Code Sarathi · Developer Workshop Submission**  
*Stack: Python 3.12 · sentence-transformers (`all-MiniLM-L6-v2`) · ChromaDB · Google Gemini API · MCP (JSON-RPC 2.0)*

---

## 1. Project Overview

**rag-to-mcp** is a 3-stage progressive AI engineering project demonstrating production-grade LLM application development, retrieval-augmented generation (RAG), and Model Context Protocol (MCP) tool integration. The project begins with a structured civic complaint classifier (**UC-0A**), progresses to a vector-backed policy document RAG server (**UC-RAG**), and culminates in an MCP tool server (**UC-MCP**) that exposes RAG retrieval capabilities directly to AI agents via standard JSON-RPC 2.0 over HTTP POST.

---

## 2. System Architecture

The three use cases form a layered architecture where each stage builds on the underlying components:

```
┌────────────────────────────────────────────────────────────────────────┐
│                        UC-MCP (MCP Tool Server)                        │
│   • Exposes JSON-RPC 2.0 endpoints (tools/list, tools/call)            │
│   • Translates tool requests into grounded RAG queries                 │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
                                    ▼
┌────────────────────────────────────────────────────────────────────────┐
│                         UC-RAG (RAG Server)                            │
│   • Chunks documents (sentence-boundary aware, ≤400 tokens)            │
│   • Vector index via ChromaDB + sentence-transformers (cosine space)   │
│   • Batch Min-Max Normalization & threshold filtering (0.6 threshold)  │
│   • Grounded generation with source citations & refusal enforcement    │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
                                    ▼
┌────────────────────────────────────────────────────────────────────────┐
│                    UC-0A (Civic Complaint Classifier)                  │
│   • R.I.C.E & CRAFT framework prompt engineering                       │
│   • Severity keyword enforcement (injury, child, school, hospital...)   │
│   • Programmatic post-processing rule enforcement                      │
└────────────────────────────────────────────────────────────────────────┘
```

---

## 3. Use Case Specifications & Execution

### UC-0A: Civic Complaint Classifier

* **Description:** Classifies raw civic complaint descriptions into standard categories and priorities, programmatically enforcing priority upgrades (`Urgent`) whenever safety/severity triggers are present.
* **Key Files:**
  * [`uc-0a/classifier.py`](file:///d:/Nasscom%20Ai%20Project/rag-to-mcp/uc-0a/classifier.py): Classifier script with Gemini API calls and programmatic rule enforcement.
  * [`uc-0a/agents.md`](file:///d:/Nasscom%20Ai%20Project/rag-to-mcp/uc-0a/agents.md): Agent definition using the R.I.C.E framework.
  * [`uc-0a/skills.md`](file:///d:/Nasscom%20Ai%20Project/rag-to-mcp/uc-0a/skills.md): Skill definitions for `classify_complaint` and `enforce_rules`.
* **Execution Command:**
  ```bash
  python uc-0a/classifier.py --input data/city-test-files/test_pune.csv --output uc-0a/results_pune.csv
  ```
* **Sample Input / Output:**
  * *Input Row:* `PM-202402`, `"Deep pothole near bus stop. School children at risk during morning hours."`
  * *Output Row:* `Category: Pothole`, `Priority: Urgent` *(Severity keyword 'school' detected)*, `Reason: "Citing description words: 'Deep pothole near bus stop. School children at'"`

---

### UC-RAG: Policy RAG Server

* **Description:** Indexes municipal policy documents (HR Leave, IT Acceptable Use, Finance Reimbursement) into ChromaDB using `all-MiniLM-L6-v2` embeddings. Performs cosine similarity search with batch min-max normalization, filters out irrelevant context below the $0.6$ threshold, and generates strictly grounded answers with chunk-level citations or exact refusal templates.
* **Key Files:**
  * [`uc-rag/rag_server.py`](file:///d:/Nasscom%20Ai%20Project/rag-to-mcp/uc-rag/rag_server.py): Complete RAG indexing, retrieval, and grounded generation server.
  * [`uc-rag/agents.md`](file:///d:/Nasscom%20Ai%20Project/rag-to-mcp/uc-rag/agents.md): RAG agent specification and context rules.
  * [`uc-rag/skills.md`](file:///d:/Nasscom%20Ai%20Project/rag-to-mcp/uc-rag/skills.md): Skill definitions for `chunk_documents` and `retrieve_and_answer`.
  * [`data/policy-documents/`](file:///d:/Nasscom%20Ai%20Project/rag-to-mcp/data/policy-documents/): Source policy text files.
* **Execution Commands:**
  ```bash
  # 1. Build and persist ChromaDB index
  python uc-rag/rag_server.py --build-index

  # 2. Run query from CLI
  python uc-rag/rag_server.py --query "What is the annual sick leave entitlement under HR policy?"
  ```
* **Sample Output (In-Scope Query):**
  * *Answer:* `"Under the HR leave policy, each employee is entitled to 12 days of paid sick leave per calendar year [policy_hr_leave.txt, chunk 0]."`
  * *Cited Chunks:* `[{'doc_name': 'policy_hr_leave.txt', 'chunk_index': 0, 'score': 1.0}]`

---

### UC-MCP: MCP Tool Server

* **Description:** Implements an HTTP POST JSON-RPC 2.0 server providing the `query_policy_documents` tool to external AI agents. Handles request parsing, tools discovery (`tools/list`), and execution (`tools/call`), returning formatted text content or structured error objects.
* **Key Files:**
  * [`uc-mcp/mcp_server.py`](file:///d:/Nasscom%20Ai%20Project/rag-to-mcp/uc-mcp/mcp_server.py): HTTP JSON-RPC 2.0 server implementation.
  * [`uc-mcp/llm_adapter.py`](file:///d:/Nasscom%20Ai%20Project/rag-to-mcp/uc-mcp/llm_adapter.py): Adapter interfacing with Gemini API and model fallbacks.
  * [`uc-mcp/test_client.py`](file:///d:/Nasscom%20Ai%20Project/rag-to-mcp/uc-mcp/test_client.py): Automated JSON-RPC verification test client.
* **Execution Commands:**
  ```bash
  # 1. Start MCP Server on port 8765
  python uc-mcp/mcp_server.py --port 8765

  # 2. Run verification client (in separate terminal)
  python uc-mcp/test_client.py --port 8765
  ```
* **Sample JSON-RPC `tools/call` Response:**
  ```json
  {
    "jsonrpc": "2.0",
    "id": 2,
    "result": {
      "content": [
        {
          "type": "text",
          "text": "Under the HR Employee Leave Policy, each employee is entitled to 12 days of paid sick leave per calendar year [policy_hr_leave.txt, Chunk 0]."
        }
      ],
      "isError": false
    }
  }
  ```

---

## 4. Setup & Environment Instructions

### Prerequisites & Dependencies
* Python 3.9+ (Tested on Python 3.12 Anaconda environment).
* Install required packages:
  ```bash
  pip install sentence-transformers chromadb google-generativeai python-dotenv
  ```

### API Key Configuration
1. Obtain a Gemini API Key from Google AI Studio.
2. Create a `.env` file in the project root:
   ```ini
   GEMINI_API_KEY=your_actual_api_key_here
   ```
   > **Security Note:** The `.env` file is excluded in `.gitignore` and must **never** be committed to version control.

### LLM Model Selection & Resiliency Fallback
* **Primary Model:** `gemini-3.6-flash`
* **Resiliency Fallback Chain:** If `gemini-3.6-flash` encounters free-tier rate limits (HTTP 429 / daily quota limit), `rag_server.py`, `classifier.py`, and `llm_adapter.py` automatically failover to `gemini-2.5-flash` and `gemini-3.5-flash` sequentially.

---

## 5. Verification & Testing Guide

To perform full end-to-end smoke testing across the entire system:

1. **UC-0A Verification:**
   ```bash
   python uc-0a/classifier.py --input data/city-test-files/test_pune.csv --output uc-0a/results_pune.csv
   ```
   Verify that output `results_pune.csv` contains classified rows and that complaints with severity keywords (`school`, `injury`, `hazard`, `fell`) have `priority: Urgent`.

2. **UC-RAG In-Scope & Out-of-Scope Testing:**
   ```bash
   # Build index
   python uc-rag/rag_server.py --build-index

   # Test in-scope query (Expects cited answer)
   python uc-rag/rag_server.py --query "What is the annual sick leave entitlement under HR policy?"

   # Test out-of-scope query (Expects refusal notice)
   python uc-rag/rag_server.py --query "What is the orbital space flight allowance?"
   ```

3. **UC-MCP JSON-RPC Server & Client Testing:**
   ```bash
   # Terminal 1: Launch MCP Server
   python uc-mcp/mcp_server.py --port 8765

   # Terminal 2: Run Client Test Harness
   python uc-mcp/test_client.py --port 8765
   ```
   Verify `tools/list` returns the `query_policy_documents` definition and `tools/call` executes policy retrieval returning `isError: false`.

---

## 6. Technical Limitations & Notes

* **Similarity Thresholding & Normalization:** ChromaDB returns raw distance scores. `rag_server.py` converts raw distance to cosine similarity ($1.0 - \text{distance}$) and applies batch Min-Max Normalization with a relevance baseline floor safeguard ($0.25$) to enforce the $0.6$ similarity threshold accurately across varying query distributions.
* **Grounding & Refusals:** When candidate chunks score below $0.6$ or fail to contain factual answers, the system returns a formatted refusal template rather than allowing LLM hallucination.
* **HTTP Transport:** The MCP server communicates via pure HTTP POST using standard JSON-RPC 2.0 without lightweight transport SDK wrappers, providing clear transport visibility for debugging.

# TracePilot — GitHub Launch Kit

## 1. Recommended Open-Source License
**MIT License** — ideal for portfolio and developer-tool repositories. It allows recruiters, reviewers, and contributors to read, run, and learn from the code with clear attribution while keeping liability disclaimed. *(Add a `LICENSE` file before publishing.)*

---

## 2. Suggested Repository Metadata
- **Name:** `tracepilot`
- **Short Description (≤ 160 chars):**  
  *Evidence-backed AI incident investigation platform combining deterministic rules, Isolation Forest ML, 9-agent LangGraph workflows, ChromaDB RAG, and local Ollama/Groq.*
- **Topics:**  
  `incident-investigation` · `observability` · `langgraph` · `chromadb` · `rag` · `isolation-forest` · `fastapi` · `react` · `typescript` · `mysql` · `ollama` · `groq` · `docker` · `pcap-analysis`

---

## 3. Pre-Push Checklist (Run Locally Before Ever Connecting a Remote)
1. Confirm `.env`, `.env.demo`, `backups/`, `*.sql*`, `private_uploads/`, `chroma_data/`, and `*.db` remain gitignored.
2. Review `git log --stat -n 5` and verify zero private customer logs or real API keys exist.
3. Run `.\.venv\Scripts\python.exe -m unittest discover -s tests`.
4. Confirm `samples/generate_samples.py` reproduces all 7 scenarios on a clean checkout.
5. Note: *Replace the synthetic dummy placeholder `gsk_supersec...` in `tests/test_phase5_security_reliability.py` only if an automated secret scanner flags test fixtures (it is not a real key).*

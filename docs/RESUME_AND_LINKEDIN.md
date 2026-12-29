# TracePilot — Resume & LinkedIn Descriptions

*(Strictly grounded in verified Phase 3–7 measured results; zero fabricated metrics.)*

---

## 1. ATS-Friendly Resume Project Entry

**TracePilot — Evidence-Backed AI Incident Investigation Platform**  
*Python, FastAPI, LangGraph, React 19, TypeScript, MySQL 8.4, ChromaDB, Scikit-learn, Ollama, Groq, Docker*

- Architected a full-stack incident investigation platform that analyzes UTF-8 JSONL logs and offline classic `.pcap` metadata using deterministic rules across 8 failure classes (plus `healthy` and `inconclusive`), achieving **100% classification accuracy and 280/280 valid citations** on a 100-case synthetic benchmark.
- Built a **9-agent LangGraph workflow** with hybrid **Ollama (local/private)** and **Groq (synthetic-only)** routing, **ChromaDB RAG** runbook retrieval, strict Pydantic output validation, and XML prompt-injection fences — guaranteeing private logs never leave the local machine.
- Trained and validated a versioned **Isolation Forest** anomaly detector (`iforest-v1.2.0`) with a domain-pattern validation gate across 270 independent synthetic windows (unused seed), improving **F1 from 0.8934 to 0.9681** and cutting false-positive rate from **56.67% to 0.00%** (while documenting `dns_failures` recall at `66.7%`).
- Engineered production reliability with a transactional worker queue (`15 s` leases, `5 s` cross-container heartbeats, `SKIP LOCKED`), **cross-process atomic SQL AI quota buckets** across API and worker containers, Argon2id/JWT security hardening, and downloadable ReportLab PDF reports.
- Delivered a responsive light/dark React 19 + Recharts dashboard (**`0 px` overflow across 6 viewports**), achieving **92% statement coverage** across **95+ passing automated tests** and Docker Compose isolation.

---

## 2. LinkedIn Project Description

I built **TracePilot**, an evidence-backed AI incident investigation platform designed to help engineers move from raw logs and packet captures to verified root-cause reports without risking hallucinations or data leaks.

**Key engineering highlights:**
- **Rules-first AI:** Python deterministically calculates failure counts, timeline buckets, and classifications across 8 failure modes before an LLM explains anything. Every AI claim must cite real evidence IDs and versioned runbooks or automatically falls back to a verified rules-only report.
- **Hybrid local + cloud privacy:** Private uploaded logs run strictly on local **Ollama**, while optional **Groq** inference handles synthetic samples with side-by-side `Compare Both` mode, RAG via **ChromaDB**, and automatic fallback.
- **Independent ML validation:** A domain-pattern validation gate on **Isolation Forest** reduced false positives from **56.67% → 0.00%** on a fresh 270-window independent synthetic dataset (`95.19%` accuracy, `0.9681` F1; honestly noting milder DNS shifts as a limitation).
- **Production-style architecture:** React 19 + TypeScript + Tailwind (light/dark themes, code-split bundles), FastAPI + MySQL 8.4 + Alembic, a separate Python worker daemon with cross-container heartbeats, cross-process SQL-backed AI quotas, and **92% test coverage**.

**Stack:** Python · FastAPI · LangGraph · ChromaDB · Scikit-learn · Ollama · Groq · React 19 · TypeScript · Tailwind CSS · Recharts · MySQL 8.4 · Docker Compose · Playwright

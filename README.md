# TracePilot — AI-Assisted Incident Investigation Platform

TracePilot helps developers investigating a failing service answer three questions in under a minute:

1. **What failed?** (Deterministic 8-class rules-first diagnosis over unique request attempts)
2. **Which records support that conclusion?** (Clickable redacted evidence `E01`–`E03` + line/packet locators)
3. **What should I check next?** (Versioned troubleshooting runbooks `R01`–`R08`, `v1`, with explicit limitations)

> Reviewers can click **Try sample incident** to run `INC-042` end-to-end without registering, uploading private logs, or configuring an LLM API key. Synthetic samples are clearly labelled and processed through the exact same API, queue, worker, parser, classifier, and ReportLab PDF pipeline as private uploads.

---

## Architecture

```mermaid
flowchart LR
    Browser["React + Vite + TypeScript Dashboard"] -->|HTTPS / REST + JWT| API["FastAPI Backend<br/>(Auth, Cases, Evidence, PDF)"]
    API --> DB["MySQL 8.4 (Docker/Prod)<br/>or SQLite (Local Standalone)"]
    API --> Store["Private Upload Storage<br/>(Random Keys, 24h Max TTL)"]
    Worker["Separate Python Worker<br/>(15s Lease / 5s Heartbeat)"] -->|Claim + Lease| DB
    Worker -->|Read| Store
    Worker --> Parser["JSONL + Scapy Classic PCAP Parser"]
    Worker --> Classifier["Deterministic 8-Class Classifier"]
    Worker --> RAG["Runbook Lookup / Optional Chroma"]
    Worker --> AI["Optional LangGraph Adapter<br/>Ollama / Opt-in Groq (Synthetic Only)"]
    Worker -->|Atomic Publish| DB
    API -->|ReportLab PDF| Browser
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the full table schema and constraints.

---

## Key Features Implemented

- **Modern SaaS Dashboard** (`frontend/`): React 19, Vite, TypeScript, Tailwind CSS, Lucide icons, Recharts interactive stacked bar chart synchronized with minute buttons, accessible data table, desktop side-by-side layout, and mobile evidence drawer.
- **FastAPI Backend** (`backend/`): `/api/v1` REST API (`POST /sessions`, `GET /samples`, `POST /cases`, `GET /cases`, `GET /cases/{id}`, `GET /cases/{id}/report` with `Accept: application/pdf` negotiation, `GET /cases/{id}/evidence`, `DELETE /cases/{id}`, P1 `POST /cases/{id}/questions`).
- **Security & Privacy**: Argon2id password hashing, short-lived HS256 JWTs (`iss`, `aud`, `exp`), guest sample-only restriction, strict cross-owner `404` isolation on every route, owner-scoped `Idempotency-Key` (`409` on conflict), field-allowlist redaction, and clock-controlled retention (raw uploads deleted after terminal processing / 24h max, derived cases expire in 7 days, explicit delete revokes immediately and purges within 15 min).
- **Separate Python Worker** (`worker/`): Transactional queue (`SELECT ... FOR UPDATE SKIP LOCKED` on MySQL 8.4; atomic conditional claim on SQLite), 15-second renewable lease, 5-second heartbeat, 1 retry within 60-second deadline, max 2 active cases per owner, and atomic publish checking lease validity and deletion state.
- **Deterministic Core Engine** (`shared/`): Bounded UTF-8 JSONL parser (10 MiB / 50k rows), UTC normalization, identical deduplication & conflicting-duplicate exclusion, Scapy offline classic `.pcap` metadata parser (25 MiB / 100k packets, rejects PCAPNG & archives), 8 failure classes (`rate_limit`, `auth_rejected`, `upstream_503`, `request_timeout`, `dns_name_error`, `tcp_refused`, `tls_cert_error`, `db_pool_timeout`) + `healthy` + `inconclusive` (`>= 3` failures and `>= 70%` dominance threshold), P1 Isolation Forest anomaly highlights, and ReportLab PDF export.
- **Versioned Runbooks & Optional AI**: Original reviewed runbooks `R01`–`R08` (`v1`), heading-based chunker, exact-class lookup for no-model mode, optional Chroma vector retrieval, fixed LangGraph workflow, Ollama local adapter (10s deadline), strictly opt-in Groq adapter for **synthetic samples only**, and strict Pydantic verifier rejecting fabricated citations or changed classifications.

---

## Quick Start — Windows PowerShell (Standalone Local Mode, No Docker Required)

If Docker/MySQL 8.4 are not installed, TracePilot runs locally using SQLite while keeping the exact same FastAPI backend, separate Python worker, and React/Vite dashboard.

### 1. Copy environment file & activate virtual environment
```powershell
Copy-Item .env.example .env
# (Optional if .venv does not exist yet)
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt -r worker\requirements.txt
```

### 2. Generate synthetic sample files & seed database
```powershell
.\.venv\Scripts\python.exe samples\generate_samples.py
$env:PYTHONPATH = "$PWD\shared;$PWD\backend;$PWD\worker"
.\.venv\Scripts\python.exe -m app.seed
```

### 3. Start Backend API (Terminal 1)
```powershell
$env:PYTHONPATH = "$PWD\shared;$PWD\backend;$PWD\worker"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### 4. Start Background Worker (Terminal 2)
```powershell
$env:PYTHONPATH = "$PWD\shared;$PWD\backend;$PWD\worker"
.\.venv\Scripts\python.exe -m app_worker.main
```

### 5. Start React Frontend (Terminal 3)
```powershell
cd frontend
npm install
npm run dev
```

### Local URLs
| Service | URL |
|---|---|
| Frontend Dashboard | http://127.0.0.1:5173 |
| FastAPI Docs (Swagger) | http://127.0.0.1:8000/docs |
| Health / Readiness | http://127.0.0.1:8000/health · http://127.0.0.1:8000/ready |

### Demo Accounts (for owner-isolation & private upload testing)
- `alice@tracepilot.demo` / `TracePilot!Alice2026`
- `bob@tracepilot.demo` / `TracePilot!Bob2026`

Or click **Try sample incident** on the workspace immediately — no login required!

---

## Quick Start — Docker Compose (MySQL 8.4)

```powershell
docker compose up --build -d
```
- Frontend: http://localhost:8081
- API: http://localhost:8000 (Swagger at `/docs`)
- MySQL 8.4: `localhost:3306`

To enable optional local Ollama AI:
```powershell
docker compose --profile ai up -d
docker exec -it tracepilot-ollama ollama pull llama3.2
# Set AI_ENABLED=true and AI_PROVIDER=ollama in .env, then restart api & worker
```

---

## Automated Testing & 100-Case Evaluation

### Run Unit & Integration Tests with Coverage
```powershell
.\.venv\Scripts\python.exe -m coverage run --source=shared,backend/app,worker/app_worker -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m coverage report -m --omit="*/__init__.py,*/seed.py,*/worker/app_worker/main.py"
```

**Latest measured results (2026-12-28, local SQLite mode):**
- **31 / 31 tests passed** (`Ran 31 tests in 14.476s — OK`)
- **81% total statement coverage** (exceeds 80% PRD target)

### Run Seeded 100-Case Evaluation Suite
```powershell
.\.venv\Scripts\python.exe evaluation\generate_eval_set.py
.\.venv\Scripts\python.exe evaluation\run_eval.py
```

**Latest measured rules-only results (`evaluation/results.json`, `seed=20261228`):**
- Failure classification: **80 / 80 (100.0%)** across all 8 classes
- Healthy controls: **10 / 10 (0 false alarms)**
- Inconclusive abstentions: **10 / 10**
- Citation validity: **280 / 280 (100.0%)**
- Latency (in-process parser + classifier): **p50 10.17 ms | p95 13.24 ms | max 13.77 ms**

*(Target notes: MySQL 8.4 `SKIP LOCKED` integration tests and live Ollama AI-assisted latency benchmarks were not run in this environment because Docker/MySQL 8.4 are not installed and Ollama server is not running.)*

---

## API Examples (PowerShell)

```powershell
# 1. Create a guest session
$sess = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/v1/sessions `
  -ContentType "application/json" -Body '{"mode":"guest"}'
$headers = @{ Authorization = "Bearer $($sess.access_token)" }

# 2. Queue INC-042
$case = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/v1/cases `
  -Headers $headers -Form @{ sample_id = "INC-042"; include_pcap = "true" }

# 3. Poll status and fetch JSON report
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/cases/$($case.id)" -Headers $headers
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/cases/$($case.id)/report" -Headers $headers

# 4. Download PDF
Invoke-WebRequest -Uri "http://127.0.0.1:8000/api/v1/cases/$($case.id)/report" `
  -Headers @{ Authorization = "Bearer $($sess.access_token)"; Accept = "application/pdf" } `
  -OutFile "tracepilot-$($case.id).pdf"
```

---

## Troubleshooting

- **Windows `No libpcap provider available`**: Scapy prints a harmless warning because live capture is disabled; offline `.pcap` reading via `PcapReader` works cleanly without Npcap.
- **Port already in use**: Stop any existing `uvicorn` or `vite` process, or pass `--port 8001`.
- **Docker / MySQL 8.4 unavailable**: Use the standalone SQLite configuration above (`DATABASE_URL=sqlite:///./data/tracepilot.db`).

---

## Phase 4 — ML Anomaly Detection, Analytics & Optimisations

- **ML Anomaly Detection** (`shared/tracepilot_shared/ml/`): Pandas + NumPy 16-feature pipeline, `StandardScaler` + `IsolationForest` (`iforest-v1.1.0`), calibrated on disjoint healthy baseline & calibration datasets (`ml_data/`). Held-out 200-window benchmark: **88.0% accuracy, 0.8654 precision, 0.9000 recall, 0.8824 F1, 0.14 FPR** (`0.646 ms/window`). Strictly isolated from deterministic root-cause classification.
- **LangGraph 9-Node Workflow**: Adds `Anomaly Detection Agent` alongside all 8 Phase 3 agents with zero duplicate LLM calls.
- **Analytics Dashboard** (`frontend/src/pages/AnalyticsPage.tsx`): Live MySQL/API-backed KPIs, Area/Line/Bar/Donut charts, Heatmap, Anomaly Detection Log, Evaluation cards, and 10×10 Confusion Matrix with date/service/severity/classification filters.
- **Database Migration `0003_phase4_ml_analytics`**: Adds `ml_model_versions`, `anomaly_results`, `anomaly_features`, and `evaluation_runs` (MySQL 8.4 + SQLite).
- **Enhanced PDF Reports**: Includes Anomaly Summary, Peak Severity, Model Version, Vector Anomaly Timeline Chart, Historical Comparison, and Recommendations.
- **Performance Optimisations**: Route code-splitting (`index.js` reduced **66.9%**: `736.47 kB` → `243.98 kB` raw / `75.02 kB` gzip), 10s TTL cache on `/api/v1/ai/status`, ChromaDB client cache, ML model singleton cache, Ollama startup warm-up, and worker heartbeat Docker healthcheck.
- **Tests & Coverage**: **65 / 65 passed** (`14` `tracepilot_dual` + `51` `tests/`), **86% code coverage**, Playwright desktop & mobile E2E passed (`0 px` overflow, `[]` console errors).

---

## Additional Docs
- [PHASE_4_PLAN.md](PHASE_4_PLAN.md) · [PHASE_4_STATUS.md](PHASE_4_STATUS.md) · [FINAL_PHASE_4_REPORT.md](FINAL_PHASE_4_REPORT.md)
- [ML_ARCHITECTURE.md](ML_ARCHITECTURE.md) · [DATASET_DOCUMENTATION.md](DATASET_DOCUMENTATION.md) · [MODEL_EVALUATION.md](MODEL_EVALUATION.md) · [PERFORMANCE_REPORT.md](PERFORMANCE_REPORT.md)
- [FINAL_PHASE_3_REPORT.md](FINAL_PHASE_3_REPORT.md)
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — Boundaries, Mermaid diagram, database schema, API reference
- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) — Sample-only public deployment guide & rollback plan
- [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) — 3-minute recruiter walkthrough script
- [evaluation/README.md](evaluation/README.md) — Evaluation benchmark methodology
- [TASKS.md](TASKS.md) — Complete phase-by-phase build checklist

# TracePilot Implementation Checklist

## Phase 1: Planning & Project Structure
- [x] Read `TracePilot_PRD_TRD_System_Architecture.pdf` and `TracePilot_Antigravity_Prompt.txt`
- [x] Inspect local runtime environment (Python 3.12.10, Node v26.15.1, npm 11.21.3, Git 2.56.1, Ollama 0.40.26; Docker/MySQL not installed locally)
- [x] Create `TASKS.md`, `.gitignore`, `.env.example`, and repository directory layout
- [x] Create Python virtual environment (`.venv`) and install pinned backend/worker/test dependencies

## Phase 2: Shared Core Engine (`shared/`)
- [x] Constants, limits, version tags, and shared Pydantic schemas
- [x] Redaction module (allowlist fields, secret stripping, query-string/IP/credential removal, case-local peer aliases)
- [x] Bounded UTF-8 JSONL log parser (10 MiB / 50,000 rows, UTC conversion, line tracking, duplicate & conflict exclusion)
- [x] Offline classic PCAP metadata parser via Scapy (25 MiB / 100,000 packets, reject PCAPNG & archives, no payload retention)
- [x] Deterministic 8-class failure classifier (`rate_limit`, `auth_rejected`, `upstream_503`, `request_timeout`, `dns_name_error`, `tcp_refused`, `tls_cert_error`, `db_pool_timeout`, `healthy`, `inconclusive`)
- [x] Clock-aligned peer/time packet matcher (2-second window, ambiguous skips, encrypted HTTP caveat)
- [x] P1 Isolation Forest anomaly timeline highlighter (isolated from classifier; reports "Baseline unavailable" when no baseline)
- [x] ReportLab PDF generator matching stored report snapshot

## Phase 3: Runbooks & Sample Data (`runbooks/`, `samples/`)
- [x] Original reviewed versioned runbooks for all 8 failure classes (`R01`–`R08`, v1)
- [x] Reproducible sample generator (`INC-042`, healthy sample, ambiguous 6×503 + 4×TIMEOUT sample)
- [x] Matching synthetic classic `.pcap` file for `INC-042` with TCP handshake at `2026-12-28T10:01:24Z`

## Phase 4: FastAPI Backend & Persistence (`backend/`)
- [x] Configuration (`config.py`), SQLAlchemy 2.0 models (`users`, `cases`, `jobs`, `uploads`, `evidence`, `reports`, `guide_chunks`, `citations`)
- [x] Alembic migrations targeting MySQL 8.4 (verified `upgrade head` against fresh SQLite DB)
- [x] Argon2 password hashing & short-lived JWT authentication (signature, issuer, audience, expiry)
- [x] Private upload blob storage with random keys and retention/expiry sweep
- [x] Transactional job queue (`SELECT ... FOR UPDATE SKIP LOCKED` on MySQL; atomic conditional claim on SQLite), 15s lease, 5s heartbeat, 1 retry within 60s deadline, max 2 active cases per owner
- [x] REST API under `/api/v1`: `POST /sessions`, `GET /samples`, `POST /cases`, `GET /cases`, `GET /cases/{id}`, `GET /cases/{id}/report` (JSON & PDF content negotiation), `GET /cases/{id}/evidence`, `DELETE /cases/{id}`, `POST /cases/{id}/questions` (P1)
- [x] Idempotent seed command for demo users and runbooks (verified run 1: 2 users / 24 guide chunks; run 2: 0 / 0)

## Phase 5: Worker, RAG, LangGraph AI & P1 Q&A (`worker/`)
- [x] Separate worker process with claim loop, heartbeat thread, and retention/deletion cleanup
- [x] Heading-based runbook chunker (350 tokens / 50 overlap), optional Chroma vector index with active version/class filter, and exact-class fallback for no-model mode
- [x] Fixed LangGraph workflow: collect facts -> retrieve runbooks -> generate via Ollama (10s deadline) or opt-in Groq (synthetic only) -> Pydantic validate -> rules-only fallback
- [x] Atomic publish checking lease token & deletion state
- [x] P1 cited case-specific Q&A endpoint with strict scope warnings

## Phase 6: React + Vite + TypeScript + Tailwind Dashboard (`frontend/`)
- [x] Design system (light surfaces, navy text, cobalt actions, teal success, amber warnings, monospace IDs/timestamps/codes)
- [x] Compact navigation rail, desktop side-by-side finding/evidence layout, mobile stacked + evidence drawer
- [x] Views: Workspace/Dashboard, Case History, New Investigation, Case Detail (with processing polling), Login
- [x] Interactive Recharts stacked per-minute chart linked to table filters and accessible data table
- [x] Evidence viewer, competing signals, cited runbook actions, limitations, rules-only/sample badges, PDF download, delete confirmation
- [x] P1 Anomaly highlights card & case-specific Q&A panel
- [x] Error boundary, loading/empty/failed/incomplete/unavailable-model states, keyboard navigation & visible focus
- [x] Clean TypeScript check (`tsc --noEmit`: 0 errors) and production Vite/Tailwind build (27.07 kB CSS, 0 warnings)

## Phase 7: Automated Testing, Evaluation & Live Verification (`tests/`, `evaluation/`)
- [x] 31/31 unit and integration tests passing with `unittest` and `coverage.py` (**81% statement coverage**)
- [x] Seeded 100-case evaluation suite (`seed=20261228`): 80/80 failure classes, 10/10 healthy, 10/10 inconclusive, 280/280 valid citations, p95 13.24 ms (rules-only in-process)
- [x] Live launch of FastAPI backend (`127.0.0.1:8000`), separate worker daemon, and Vite frontend (`127.0.0.1:5173`)
- [x] Live HTTP/proxy end-to-end verification (Vite proxy -> FastAPI -> separate worker -> PDF -> P1 Q&A -> delete 404)
- [ ] Live Chrome UI click-through (blocked: `chrome_devtools` MCP server not configured in this session; verified via HTTP smoke test & production build instead)

## Phase 8: Docker, Documentation & Delivery (`docs/`, `README.md`)
- [x] `docker-compose.yml` (MySQL 8.4, API, worker, frontend, optional Ollama `ai` profile), Dockerfiles, nginx config
- [x] `README.md` with Windows PowerShell + Docker startup instructions, Mermaid architecture diagram, schema, API examples, evaluation report, troubleshooting
- [x] `docs/ARCHITECTURE.md`, `docs/DEPLOYMENT.md`, `docs/DEMO_SCRIPT.md`, `evaluation/README.md`
- [x] Final honest verification summary

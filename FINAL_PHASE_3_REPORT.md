# TracePilot — Final Phase 3 Acceptance Report

**Date:** 2026-12-29  
**Target Stack:** Docker Compose (`tracepilot-mysql` MySQL 8.4.13, `tracepilot-api`, `tracepilot-worker`, `tracepilot-frontend` on `http://localhost:8081`) + host Ollama (`llama3.2`, `nomic-embed-text`) + Groq API (`openai/gpt-oss-20b`)  
**Verdict:** **PASS** (12 / 12 acceptance items verified with live measured outputs; all discovered issues fixed and re-verified; Phase 4 not started)

---

## Live Application URLs & Container Health

- **Frontend (Docker Nginx):** `http://localhost:8081` (host port `8081` → container port `80`; unrelated host process on `8080` left untouched)
- **FastAPI Backend:** `http://localhost:8000` (health: `/health`, readiness: `/ready`, proxied under `http://localhost:8081/api/v1/*`)
- **MySQL 8.4:** `localhost:3306` (`tracepilot`, database volumes preserved)

| Container | Image | Status | Restarts | Ports | Notes |
| --- | --- | --- | --- | --- | --- |
| `tracepilot-mysql` | `mysql:8.4` | running (healthy) | `0` | `3306->3306` | MySQL `8.4.13`, 11 tables |
| `tracepilot-api` | `tracepilot-api` | running (healthy) | `1`* | `8000->8000` | `chromadb==1.0.9`, `posthog==5.4.0`, `fastapi==0.115.9`, `langgraph==0.4.3` |
| `tracepilot-worker` | `tracepilot-worker` | running | `2`* | — | Indexed 24 runbook chunks into ChromaDB via `ollama:nomic-embed-text` |
| `tracepilot-frontend` | `tracepilot-frontend` | running | `0` | `8081->80` | Dynamic Docker DNS resolver (`127.0.0.11`) + `proxy_read_timeout 120s` |

\* `api` (`1`) and `worker` (`2`) restarted automatically when `docker compose restart mysql api worker` brought them up before MySQL finished restarting (~2s connection-refused window); both stabilized immediately and processed all subsequent live investigations cleanly.

---

## 12-Item Acceptance Matrix

| # | Acceptance Item | Status | Actual Measured Evidence |
| --- | --- | --- | --- |
| 1 | MySQL database connectivity | **PASS** | `MYSQL_VERSION: 8.4.13`; all 11 tables verified (`alembic_version`: 1, `cases`: 8, `chat_messages`: 14, `citations`: 29, `evidence`: 1041, `guide_chunks`: 24, `jobs`: 8, `provider_metrics`: 20, `reports`: 8, `uploads`: 15, `users`: 8). |
| 2 | Registration & login | **PASS** | `POST /api/v1/sessions/register` → `201`; duplicate email → `409`; `POST /api/v1/sessions` → `200`; zero `gsk_` or secret leakage in `/api/v1/ai/status` or `/api/v1/ai/metrics`. |
| 3 | `INC-042` through Docker worker | **PASS** | Case `INC-042-049E3E`: `state=completed`, `classification=rate_limit`, `attempts=200`, `failures=150`, `successes=50`, `failure_rate_pct=75.0`, `mode=assisted`. |
| 4 | Ollama & Groq live inference | **PASS** | **Groq** (`openai/gpt-oss-20b`): `verified=true`, `1,569.9 ms`, `1,848` tokens (`810` prompt / `1,038` completion). **Ollama** (`llama3.2`): `verified=true`, `18,538.95 ms`, `888` tokens (`717` prompt / `171` completion). Cumulative MySQL telemetry (`/api/v1/ai/metrics`): Groq `12` calls (`avg 1,273.7 ms`, `15,663` tokens), Ollama `8` calls (`avg 18,003.3 ms`, `5,787` tokens). |
| 5 | All 8 LangGraph agents | **PASS** | Verified in persisted MySQL report `agent_trace` (`count=8`): Incident Investigation Agent, Log Analysis Agent, Network Analysis Agent, RAG Retrieval Agent, Root Cause Analysis Agent, Recommendation Agent, Evidence Verification Agent, Report Generation Agent. `tracepilot_dual` summary recorded `mode="compare"`, `attempts=200`, `failed=150`. |
| 6 | ChromaDB RAG retrieval | **PASS** | `GET /api/v1/ai/status` → `rag: { installed: true, ready: true, collection: "tracepilot_runbooks", chunk_count: 24, embedding_backend: "ollama:nomic-embed-text" }`. Standalone `GET /api/v1/ai/rag/search?q=HTTP+429+quota+rate+limiting+retry+after&failure_class=rate_limit&top_k=3` → `source="chroma"`, `count=3`, top hit `R01:v1:s2` (similarity `0.748`). Zero PostHog telemetry errors. |
| 7 | AI chatbot & conversation persistence | **PASS** | `POST /api/v1/cases/INC-042-049E3E/questions`: Q1 (`compare`) returned `2` provider variants (`mode=assisted`, `provider=groq`, `1,101.29 ms`, `rag_source=chroma`); Q2 (`auto`) returned `mode=assisted` (`provider=groq`, `840.46 ms`, `rag_source=chroma`). `GET /api/v1/cases/INC-042-049E3E/messages` returned `4` persisted rows from MySQL. |
| 8 | Custom JSONL & PCAP uploads | **PASS** | Case `INC-1E43D2E6` (`private_accept.jsonl` + `inc_042.pcap`, spoofed `ai_provider=compare`): `classification=auth_rejected`, `7/6/1`, `pcap_attached=true`, `pcap_packets_inspected=4`, `pcap_packets_retained=3`, `fallback_reason="groq_blocked_for_private_data"`, `dual_router.notice="private_local_only"`, `versions.ai_provider="ollama"`, `versions.ai_model="llama3.2"`, Groq never called. |
| 9 | PDF export & incident history | **PASS** | `GET /api/v1/cases/INC-042-049E3E/report` (`Accept: application/pdf`) → `200`, `application/pdf`, `7,487` bytes (`%PDF` header). `GET /api/v1/cases` returned both created cases. |
| 10 | Database persistence after restart | **PASS** | After `docker compose restart mysql api worker`, MySQL retained all rows verbatim (`cases=6`, `chat_messages=12`, `reports=6`, `provider_metrics=16`, `users=7` at that snapshot). After fixing Nginx upstream DNS caching, `verify_persist` confirmed `post_restart_login=200`, `INC-042-049E3E` report + `4` chat messages persisted, `INC-1E43D2E6` report persisted, and cleanup deletion returned `202` → `404`. |
| 11 | Playwright browser E2E tests | **PASS** | `TRACEPILOT_BASE_URL=http://localhost:8081 .\.venv\Scripts\python.exe tests/e2e/test_playwright_e2e.py` exited `0` (`1m 07s`): workspace loaded, AI settings RAG search, register (`e2e-1798487381@tracepilot.test`), `INC-042` Compare Both + `10:01` filter + `E02`, chatbot (`2` persisted messages), PDF download (`7,253` bytes), mobile `390×844` (`0 px` overflow + drawer), private JSONL upload locked to Ollama (`INC-80E8216A`), delete verified, `console_errors: []`, `page_errors: []`. |
| 12 | Automated regression tests & coverage | **PASS** | `tracepilot_dual.test_router`: **14 / 14 passed** (`0.091 s`). `tests/`: **44 / 44 passed** (`72.344 s`). **Total: 58 / 58 passed.** Statement coverage: **81%** (`3,047` statements, `573` missed). |

---

## Issues Discovered & Fixed During Final Acceptance

1. **Docker `api` pip dependency conflict:** `chromadb==1.0.9` requires `fastapi==0.115.9`, while [backend/requirements.txt](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/backend/requirements.txt) pinned `0.115.12`. Updated to `fastapi==0.115.9` and rebuilt `api` and `worker`.
2. **Nginx stale upstream IP after `api` restart (`502 Bad Gateway`):** [frontend/nginx.conf](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/frontend/nginx.conf) used a static `proxy_pass http://api:8000;`. Added `resolver 127.0.0.11 valid=10s ipv6=off;`, dynamic `$api_upstream`, and `proxy_read_timeout 120s;`, rebuilt `frontend`, and verified post-restart HTTP persistence (`200`).
3. **Offline test isolation for ChromaDB:** In the offline sandbox, [test_api_integration.py](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/tests/test_api_integration.py) and [test_phase3_integration.py](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/tests/test_phase3_integration.py) hit the workspace `chroma_data` directory and timed out against unreachable host Ollama (`>15s` lease without worker heartbeat). Isolated `CHROMA_PERSIST_DIR` to per-module temp directories so the 58-test suite stays deterministic offline.
4. **Configurable Playwright base URL:** Updated [test_playwright_e2e.py](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/tests/e2e/test_playwright_e2e.py) to read `TRACEPILOT_BASE_URL` (defaulting to `http://localhost:8081`).

---

## Non-Blocking Observations

- **Cold-load Ollama latency:** On the very first `INC-042` Compare Both run immediately after worker startup (`INC-042-33355C`), `llama3.2` timed out (`model_timeout`) while swapping into memory after `nomic-embed-text`; Groq succeeded (`1,783.47 ms`, `verified=true`), so the report completed cleanly. All subsequent Ollama calls (including `INC-042-049E3E`, `INC-1E43D2E6`, and Playwright `INC-042-07717F`/`INC-80E8216A`) succeeded (`verified=true`, ~`13.6–18.6 s`).
- **Frontend bundle warning:** Vite emits a non-blocking warning that the main JS chunk (`736.47 kB` raw / `205.03 kB` gzip) exceeds `500 kB`.
- **Residual acceptance data:** A few earlier exploratory cases created before the final cleanup check remain in MySQL (`cases=8`, `users=8`) alongside the seeded demo accounts (`alice@tracepilot.demo`, `bob@tracepilot.demo`, `guest`). They are isolated per user and can be deleted from Case History if desired.

---

## Final Verdict

**PASS** — TracePilot Phase 3 is verified end-to-end on the live Docker Compose + MySQL 8.4 stack with both Ollama and Groq inference, ChromaDB RAG (`ollama:nomic-embed-text`), 8-agent LangGraph orchestration, strict private-upload isolation, persistent chatbot history, Scapy PCAP parsing, PDF export, post-restart persistence, Playwright E2E (desktop + mobile), and 58/58 regression tests at 81% coverage. All four Docker containers remain running for manual verification. **Phase 4 has not been started.**

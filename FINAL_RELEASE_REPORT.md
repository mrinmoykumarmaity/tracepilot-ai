# TracePilot Final Release Report (`v7.0.0-release-stable`)

**Release Date:** 2026-12-29  
**Branch:** `phase6-ui-polish`  
**Previous Baseline:** `v6.3.0-public-release-stable` (`3e0b01124b1ce462f334f53b3f571acd4d7b63f6`)  
**Public Guest Access URL:** `https://dare-acute-charity-steam.trycloudflare.com`  
**Overall Release Verdict:** **PASS**

---

## 1. Live Infrastructure & Container Health

All **9 Docker containers** across both isolated Compose projects verified healthy/running:

### Isolated Public Guest Access Stack (`tracepilot-demo`)
| Container | Status | Ports / Exposure |
|-----------|--------|------------------|
| `tracepilot-demo-mysql` | Up, **healthy** | Internal `3306/tcp` only (not exposed to host/internet) |
| `tracepilot-demo-api` | Up, **healthy** | Internal `8000/tcp` only (proxied via Nginx) |
| `tracepilot-demo-worker` | Up, **healthy** | No ports |
| `tracepilot-demo-frontend` | Up | `127.0.0.1:8090->80/tcp` (fronted by Cloudflare HTTP/2 Quick Tunnel) |

### Private Development Stack (`tracepilot`)
| Container | Status | Ports |
|-----------|--------|-------|
| `tracepilot-mysql` | Up, **healthy** | `3306->3306/tcp` |
| `tracepilot-api` | Up, **healthy** | `8000->8000/tcp` |
| `tracepilot-worker` | Up, **healthy** | No ports |
| `tracepilot-frontend` | Up | `8081->80/tcp` |
| `tracepilot-adminer` | Up | `127.0.0.1:8085->8080/tcp` |

- **Database isolation confirmed (`tracepilot_demo`):** `CASES_BY_SAMPLE: [(1, 10)]` — 100% synthetic sample investigations, **0 private cases**.

---

## 2. Live MySQL 8.4 Schema Verification (16 Tables)

- **Alembic revision:** `[('0004_ai_quota_buckets',)]`
- **Table count:** **16**
- **Verified tables:**
  `ai_quota_buckets`, `alembic_version`, `anomaly_features`, `anomaly_results`, `cases`, `chat_messages`, `citations`, `evaluation_runs`, `evidence`, `guide_chunks`, `jobs`, `ml_model_versions`, `provider_metrics`, `reports`, `uploads`, `users`
- **Worker import verified:** `AIQuotaBucket` and `reserve_demo_ai_quota` import cleanly inside `tracepilot-demo-worker`.

---

## 3. Cross-Container MySQL 8.4 Concurrent Quota Test

Executed **6 simultaneous OS processes** spanning **both containers** (**3 inside `tracepilot-demo-api` + 3 inside `tracepilot-demo-worker`**) racing to reserve slots against the same synthetic isolated bucket (`2099-01-01`, `demo_ai_max_calls_global_per_day=3`, `demo_ai_max_calls_per_guest=6`, zero real AI calls):

| Process Tag | Outcome | Fallback Reason |
|-------------|---------|-----------------|
| `api-1` | **ALLOWED** (`auto`) | `null` |
| `worker-1` | **ALLOWED** (`auto`) | `null` |
| `api-2` | **ALLOWED** (`auto`) | `null` |
| `worker-2` | **BLOCKED** (`disabled`) | `demo_quota_exceeded_global` |
| `api-3` | **BLOCKED** (`disabled`) | `demo_quota_exceeded_global` |
| `worker-3` | **BLOCKED** (`disabled`) | `demo_quota_exceeded_global` |

- **Final persisted MySQL buckets:** `global:2099-01-01 = 3`, `guest:2099-01-01:test-p7-mysql-race = 3`.
- **Exception refund verified:** An earlier run where the test harness threw `AttributeError` cleanly refunded all reserved slots back to `0`.
- **Cleanup verified:** Synthetic `2099-01-01` test rows deleted (`POST_CLEAN_OK`).
- **Additional SQLite multi-process test:** `tests/test_phase7_cross_process_quota.py` spawned 6 OS processes racing on limit `3` → strictly `3` allowed, `3` blocked.

---

## 4. Public Website, AI, RAG, Chatbot & Security Verification

Verified directly against **`https://dare-acute-charity-steam.trycloudflare.com`** (tunnel NOT restarted; obsolete URL NOT probed; **zero paid Groq API calls executed during finalization**):

### Functionality & AI Connectivity
| Check | Actual Measured Result |
|-------|------------------------|
| Landing page (`GET /`) | `200 OK`, contains `TracePilot` |
| Sample catalog (`GET /api/v1/samples`) | `200 OK`, **7** synthetic scenarios |
| Guest session (`POST /api/v1/sessions`) | `200 OK`, `role: guest` |
| AI status (`GET /api/v1/ai/status`) | `ai_enabled: true`, `default_provider: auto`, **Ollama** reachable (`69.1 ms`, `llama3.2` + `nomic-embed-text`), **Groq** reachable (`561.6 ms`, `openai/gpt-oss-20b`, `synthetic_only: true`), **ChromaDB** ready (`24` chunks) |
| Live RAG semantic search (`GET /api/v1/ai/rag/search?q=rate+limit+429&top_k=3`) | `source: chroma`, `count: 3` |
| Live local Ollama investigation (`INC-042-A9E97B`) | `POST 202` → worker `completed` → `50` evidence rows → quota incremented atomically (`global_used: 3 → 4`) → `DELETE 202` |
| Live PDF export (`GET /api/v1/cases/INC-042-6A601A/report`, `Accept: application/pdf`) | `200 OK`, `application/pdf`, `8,054 B`, magic `b'%PDF'` |
| Live local Ollama chatbot + RAG (`POST /api/v1/cases/INC-042-6A601A/questions`, `provider: ollama`) | `200 OK`, `provider: ollama`, `model: llama3.2`, `16,225.2 ms`, `rag_source: chroma`, `in_scope: true`, cited `['E01', 'E02']`, quota incremented atomically (`global_used: 4 → 5`) → `DELETE 202` |
| Prior persisted live Groq telemetry (`tracepilot_demo.provider_metrics`) | Report explanation `openai/gpt-oss-20b` (`2,140.5 ms`, `2,045` tok); chatbot `openai/gpt-oss-20b` (`1,034.6 ms`, `1,045` tok); Ollama report `llama3.2` (`27,881.2 ms`, `852` tok) |

### Security Restrictions (Public Guest Access)
| Attack / Restricted Action | HTTP Status | Result |
|----------------------------|-------------|--------|
| `POST /api/v1/sessions/register` | **`403`** | **BLOCKED** |
| `POST /api/v1/sessions` (`mode: "login"`) | **`403`** | **BLOCKED** |
| `POST /api/v1/ai/rag/reindex` | **`403`** | **BLOCKED** |
| `GET /api/v1/monitoring/health` | **`403`** | **BLOCKED** |
| `POST /api/v1/cases` (multipart private file upload) | **`403`** | **BLOCKED** |
| `GET /api/v1/cases` (unauthenticated) | **`401`** | **BLOCKED** |
| `OPTIONS /api/v1/samples` (`Origin: https://evil.example.com`) | **`Disallowed CORS origin`** | **BLOCKED** |

---

## 5. Automated Regression Suite & Coverage

| Suite | Result | Duration |
|-------|--------|----------|
| `tracepilot_dual.test_router` | **14 / 14 PASS** | `0.161 s` |
| `unittest discover -s tests` (includes Alembic `0001→0004→0002→0004`, SQLite multi-process quota, security, ML, worker, PDF, API) | **83 / 83 PASS** | `29.436 s` |
| **Total** | **97 / 97 PASS** | |
| **Statement Coverage** (`coverage report --omit="*/__init__.py,*/seed.py,*/worker/app_worker/main.py"`) | **91%** (`4,424` stmts, `393` missed) | |

---

## 6. Secret Scan & Documentation Status

- **Secret scan:** Scanned all tracked/untracked non-ignored files plus full `git log -p --all` patch history (masked prefixes only — zero raw secret values printed). **0 real secrets found**, **0 forbidden filenames** in Git history (`.env`, `.env.demo`, `backups/`, `*.sql.gz`, `private_uploads/`, `chroma_data/`, `*.pem`, `*.key`).
- **Release & career documentation included:**
  - [`README.md`](README.md) (3 Mermaid diagrams, REST API table, 6 sanitized screenshots, deployment & troubleshooting, honest metrics)
  - [`PHASE_7_REPORT.md`](PHASE_7_REPORT.md)
  - [`docs/GITHUB_LAUNCH_KIT.md`](docs/GITHUB_LAUNCH_KIT.md) (MIT license recommendation, description, 14 topics)
  - [`docs/RESUME_AND_LINKEDIN.md`](docs/RESUME_AND_LINKEDIN.md)
  - [`docs/INTERVIEW_QA_30.md`](docs/INTERVIEW_QA_30.md) (30 technical Q&As)
  - [`docs/DEMO_SCRIPT_5MIN.md`](docs/DEMO_SCRIPT_5MIN.md)
  - [`docs/screenshots/`](docs/screenshots/) (6 sanitized synthetic PNG screenshots)

---

## 7. Honest Remaining Limitations

1. **Synthetic ML DNS recall:** On held-out independent synthetic data (`ml_data/independent_validation_v2.csv`, seed `91827364`, 270 windows), `iforest-v1.2.0` reached `95.19%` accuracy / `0.9681` F1 / `0.00%` FPR, with `dns_failures` recall at `20/30` (`66.7%`) and `high_latency` at `27/30` (`90.0%`). Real production traffic requires retraining/calibration against real baselines.
2. **Small AI latency sample & pending Compare Both p95:** Local warm direct Ollama `/api/generate` benchmark is `n=4` (`avg 17.13 s / p50 15.86 s / p95 20.36 s / p99 20.97 s`; cold `n=1` `27.01 s`). Multi-run live `Compare Both` `p95` remains `PENDING` (no paid Groq batch runs executed).
3. **Coverage exclusions:** `91%` excludes `*/__init__.py`, `*/seed.py`, and `*/worker/app_worker/main.py`.
4. **Single-instance HTTP rate limiting:** Endpoint rate limiting (`backend/app/rate_limit.py`) is in-memory per API instance; AI usage quotas (`ai_quota_buckets`) are SQL-backed and shared across processes/containers.
5. **Ephemeral Quick Tunnel:** Cloudflare Quick Tunnel URLs change if the `cloudflared` process restarts.

---

## 8. Final Restrictions Confirmation

- Pushed to GitHub: **NO** (local-only commit + annotated tag `v7.0.0-release-stable`)
- Database volumes deleted: **NO**
- Cloudflare tunnel restarted: **NO**
- Credentials exposed: **NO**
- Paid API calls executed during finalization: **NO**

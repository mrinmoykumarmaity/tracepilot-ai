# TracePilot — Evidence-Backed AI Incident Investigation Platform

**Investigate application incidents with AI and evidence.**  
TracePilot analyzes application logs (`.jsonl`) and optional offline classic network captures (`.pcap`), computes deterministic root-cause classifications and Isolation Forest anomaly scores, retrieves versioned troubleshooting runbooks via ChromaDB RAG, and generates verified, downloadable PDF incident reports with an incident-specific AI chatbot.

> **Live Guest Access (temporary HTTP/2 tunnel while host runs):** `https://dare-acute-charity-steam.trycloudflare.com`  
> *Sample-only guest access with daily AI usage limits and automatic rules-only fallback. No API key or registration required.*

---

## 1. The Real-World Problem & Solution

**Problem:** During outages, engineers waste critical minutes manually correlating noisy JSON logs, packet captures, and internal runbooks. Sending raw logs directly to external LLMs risks **hallucinated root causes** and **leaking sensitive data**.

**TracePilot's Solution:**
- **Deterministic Rules First:** Python computes every attempt count, failure rate, timeline bucket, and classification across 8 canonical failure classes (`rate_limit`, `auth_rejected`, `upstream_503`, `request_timeout`, `dns_name_error`, `tcp_refused`, `tls_cert_error`, `db_pool_timeout`), plus `healthy` and `inconclusive` abstentions.
- **ML Anomaly Detection (Separate from Rules):** Scikit-learn Isolation Forest (`iforest-v1.2.0`) trained on separate healthy baselines flags unusual traffic, error, latency, and connection patterns using a domain-pattern validation gate (`0.00%` FPR on synthetic independent validation).
- **Hybrid AI with Hard Privacy Boundaries:** Local **Ollama** processes private uploaded logs offline. **Groq** is restricted strictly to verified built-in synthetic samples (`Auto`, `Groq`, `Ollama`, or `Compare Both` side-by-side).
- **Evidence Verification Gate:** Every LLM sentence must reference real evidence IDs (`E01`–`E03`), versioned runbook citations (`R01:v1:s2`), and allowed action codes — otherwise TracePilot automatically falls back to the verified rules-only report.

---

## 2. Screenshots (Synthetic Data Only)

| Landing Page | Investigation Dashboard |
| :---: | :---: |
| ![TracePilot Landing Page](docs/screenshots/01_landing_page.png) | ![TracePilot Dashboard](docs/screenshots/03_dashboard.png) |

| Side-by-Side AI Comparison | Analytics & ML Evaluation |
| :---: | :---: |
| ![Side-by-Side AI Comparison](docs/screenshots/06_ai_comparison.png) | ![Analytics Dashboard](docs/screenshots/09_analytics.png) |

| Dark Mode Workspace | Mobile Responsive (`390×844`) |
| :---: | :---: |
| ![Dark Mode](docs/screenshots/12_dark_mode.png) | ![Mobile Dashboard](docs/screenshots/11_mobile_dashboard.png) |

---

## 3. Core Features & Technology Stack

- **Frontend:** React 19, Vite 6, TypeScript, Tailwind CSS (light/dark CSS variable tokens), Recharts, Lucide icons, route-level code splitting (`React.lazy`).
- **Backend API:** FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic (`0001`–`0004`), Argon2id password hashing, HS256 JWT (`exp`/`iat`/`iss`/`aud`), sliding-window rate limiter, structured JSON logging with secret scrubbing.
- **Database:** MySQL 8.4 (Docker Compose default) with full SQLite standalone compatibility.
- **Worker & Queue:** Dedicated Python daemon with `15 s` renewable leases, `5 s` cross-container heartbeat (`<private_storage_dir>/.worker_heartbeat`), `SELECT ... FOR UPDATE SKIP LOCKED` on MySQL, atomic publish, exponential backoff, soft-delete retention sweeps, and cross-process atomic AI quota buckets (`ai_quota_buckets`).
- **AI, RAG & ML:** LangGraph (9-node workflow), `tracepilot_dual` single-pass router, Ollama (`llama3.2` + `nomic-embed-text`), optional Groq API (`openai/gpt-oss-20b`), ChromaDB persistent vector store (`R01`–`R08` runbooks), Scikit-learn Isolation Forest, Pandas, NumPy, ReportLab PDF export.
- **7 Built-In Synthetic Scenarios:** `INC-042` (`rate_limit` + TCP `.pcap`), `SAMPLE-SERVER-503`, `SAMPLE-AUTH-401`, `SAMPLE-DNS-NXDOMAIN`, `SAMPLE-TIMEOUT`, `SAMPLE-HEALTHY`, `SAMPLE-AMBIGUOUS`.

---

## 4. System Architecture

```mermaid
flowchart LR
  User["Browser (Desktop / Mobile)"] --> Nginx["Nginx Frontend (:8081 / :8090)"]
  Nginx --> API["FastAPI REST API (:8000)"]
  API --> DB["MySQL 8.4 / SQLite"]
  API --> SharedVol["Shared Volume (uploads + heartbeat)"]
  Worker["Python Worker Daemon"] --> DB
  Worker --> SharedVol
  Worker --> Chroma["ChromaDB Vector Store (R01-R08)"]
  Worker --> ML["Isolation Forest (iforest-v1.2.0)"]
  Worker --> Ollama["Ollama Local (Private + Samples)"]
  Worker --> Groq["Groq API (Synthetic Samples Only)"]
  API --> Chroma
```

---

## 5. Nine-Agent LangGraph Investigation Workflow

```mermaid
flowchart TD
  A["1. Incident Investigation Agent"] --> B["2. Log Analysis Agent"]
  B --> C["3. Network Analysis Agent (PCAP)"]
  C --> D["4. Anomaly Detection Agent (Isolation Forest)"]
  D --> E["5. RAG Retrieval Agent (ChromaDB)"]
  E --> F["6. Root Cause Analysis Agent (Single-Pass Hybrid AI)"]
  F --> G["7. Recommendation Agent (Runbook-Grounded)"]
  G --> H["8. Evidence Verification Agent (Strict Citation Gate)"]
  H --> I["9. Report Generation Agent (VerifiedReport + PDF)"]
```

---

## 6. Database ER Diagram

```mermaid
erDiagram
  users ||--o{ cases : owns
  cases ||--|| jobs : tracks
  cases ||--o{ uploads : stores
  cases ||--o{ evidence : records
  cases ||--o| reports : publishes
  cases ||--o{ citations : links
  cases ||--o{ chat_messages : contains
  cases ||--o{ provider_metrics : measures
  cases ||--o| anomaly_results : summarizes
  cases ||--o{ anomaly_features : engineers
  guide_chunks ||--o{ citations : referenced_by
  ml_model_versions ||--o{ anomaly_results : scores
  ai_quota_buckets {
    string bucket_key PK
    string day_utc
    string scope
    int used_count
  }
  evaluation_runs {
    string id PK
    string run_type
    float accuracy_pct
  }
```

---

## 7. REST API Reference (`/api/v1`)

| Method | Endpoint | Auth | Purpose |
| --- | --- | :---: | --- |
| `POST` | `/sessions` | Public | Guest session (`mode="guest"`) or password login (`mode="login"`, blocked in `sample_only`) |
| `POST` | `/sessions/register` | Public | Register account (blocked `403` in `sample_only`) |
| `GET` | `/samples` | Public | List 7 synthetic scenarios & current `upload_mode` |
| `POST` | `/cases` | JWT | Launch sample case or upload private `.jsonl` (+ optional `.pcap`); idempotent |
| `GET` | `/cases` | JWT | Owner-scoped paginated case history |
| `GET` | `/cases/{id}` | JWT | Job state, stage timings, input quality |
| `GET` | `/cases/{id}/report` | JWT | Verified report JSON (`Accept: application/pdf` exports PDF) |
| `GET` | `/cases/{id}/evidence` | JWT | Minute-filtered evidence records (`E01`–`E03`, attempt rows) |
| `POST` | `/cases/{id}/analyze` | JWT | Re-run hybrid AI analysis (`ollama`, `groq`, `auto`, `compare`) |
| `POST` | `/cases/{id}/questions` | JWT | Incident-specific cited AI chatbot |
| `GET` | `/cases/{id}/messages` | JWT | Persisted chat history (owner-isolated) |
| `DELETE` | `/cases/{id}` | JWT | Soft-delete case (purged after 15 min) |
| `GET` | `/analytics/overview` | JWT | KPIs, severity & root-cause distributions, service heatmap |
| `GET` | `/analytics/trends` | JWT | Volume, latency, error rate & anomaly trends |
| `GET` | `/analytics/anomalies` | JWT | Isolation Forest findings log |
| `GET` | `/analytics/evaluation` | Public | Held-out classification & anomaly benchmark metrics |
| `GET` | `/analytics/provider-performance` | JWT | Provider latency, token, and fallback telemetry |
| `GET` | `/analytics/historical-comparison/{id}` | JWT | Compare incident against prior comparable cases |
| `GET` | `/ai/status` | Public | Live Ollama/Groq/ChromaDB connectivity (10s cache, zero secrets) |
| `GET` | `/ai/demo-quota` | JWT | Current session & global UTC-day demo AI quota |
| `GET` | `/ai/rag/search` | Public | Semantic search across runbooks (`R01`–`R08`) |
| `POST` | `/ai/rag/reindex` | Public/Admin | Rebuild ChromaDB runbook index (blocked `403` in `sample_only`) |
| `GET` | `/monitoring/health` | JWT (non-guest) | DB latency, worker heartbeat, queue, ML, disk scope (blocked `403` for guests/`sample_only`) |

---

## 8. Quick Start (Docker Compose — Windows PowerShell)

### Local Private Stack (`http://localhost:8081`)
```powershell
Copy-Item .env.example .env
docker compose up -d --build
docker compose ps -a
```

### Isolated Public Guest Stack (`http://127.0.0.1:8090`, No Adminer / No Exposed DB)
```powershell
Copy-Item .env.demo.example .env.demo
# Set strong random passwords & 32+ char JWT secret in .env.demo
docker compose -f docker-compose.demo.yml --env-file .env.demo up -d --build
```

### Standalone Tests (SQLite, Zero Docker / Zero Paid APIs)
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt -r worker/requirements.txt
.\.venv\Scripts\python.exe samples/generate_samples.py
.\.venv\Scripts\python.exe -m unittest tracepilot_dual.test_router
.\.venv\Scripts\python.exe -m unittest discover -s tests
```

---

## 9. Evaluation Results & Honest Limitations

| Evaluation | Dataset | Measured Result | Limitation |
| --- | --- | --- | --- |
| Deterministic Classification | 100 synthetic cases (10 classes) | **100.0%** accuracy · **280/280** valid citations | Synthetic rules-only evaluation |
| ML Anomaly (`iforest-v1.2.0`) | 270 independent synthetic windows (seed `91827364`) | **95.19%** acc · **1.0000** prec · **0.9381** rec · **0.9681** F1 · **0.00%** FPR | **`dns_failures` 20/30 (66.7%)**; synthetic distributions require real production baselines |
| Ollama Optimisation (`llama3.2`) | Direct `/api/generate` (`n=4` warm, `n=1` cold) | Warm `p50` **15.86 s** / `p95` **20.36 s** · Cold **27.01 s** | Small `n=4` warm sample; Compare Both multi-run `p95` **PENDING** |
| Automated Tests & Coverage | Unit + integration + multi-process quota | **97 / 97** passing tests · **91%** statement coverage (`4,424` stmts, `393` missed) | Excludes `__init__.py`, `seed.py`, `worker/app_worker/main.py` |

*(Full breakdowns: [MODEL_EVALUATION.md](MODEL_EVALUATION.md), [PERFORMANCE_REPORT.md](PERFORMANCE_REPORT.md), [SECURITY.md](SECURITY.md), [PRIVACY.md](PRIVACY.md), [TESTING.md](TESTING.md).)*

---

## 10. Security & Privacy Architecture
- **Triple-enforced local privacy:** Private uploaded logs (`is_sample=False`) are blocked from Groq across API, router, and adapter layers — including retries, fallback, and chatbot conversations.
- **Guest Access isolation (`UPLOAD_MODE=sample_only`):** Registration, password login, private uploads, admin health metrics, and RAG reindex all return `403`.
- **Cross-process atomic AI quotas:** Shared SQL `ai_quota_buckets` table (Alembic `0004_ai_quota_buckets`, 16 MySQL tables total) enforces `DEMO_AI_MAX_CALLS_PER_GUEST` (`6/day`) and `DEMO_AI_MAX_CALLS_GLOBAL_PER_DAY` (`40/day`) across both `api` and `worker` processes (`SELECT ... FOR UPDATE` on MySQL, atomic conditional `UPDATE` on SQLite). Verified live across 6 concurrent OS processes spanning both `api` and `worker` containers (`3` allowed / `3` blocked, zero deadlocks).
- **Hardening:** Argon2id hashing, HS256 JWT (`exp`/`iat`/`iss`/`aud`), 5 HTTP security headers, XML `<untrusted_*>` prompt-injection fences, JSON log secret scrubbing, and cross-owner `404` isolation.

---

## 11. Troubleshooting & Deployment Tips
- **Port `8080` already in use:** TracePilot frontend runs on `8081` (private) and `8090` (isolated guest stack).
- **Cloudflare Quick Tunnel drops on QUIC:** Run `cloudflared tunnel --no-autoupdate --protocol http2 --url http://127.0.0.1:8090`, update `DEMO_PUBLIC_ORIGIN` in `.env.demo`, and run `docker compose -f docker-compose.demo.yml --env-file .env.demo up -d --no-deps api`.
- **Adminer MySQL login:** Dev compose binds Adminer strictly to `127.0.0.1:8085` (never expose publicly). Copy `MYSQL_PASSWORD` from `.env` or the fallback default in `docker-compose.yml`.
- **Disk monitoring:** Inside Docker, `/api/v1/monitoring/health` reports the **Docker VM** filesystem (`container_vm_filesystem`). Monitor Windows host `C:` free space separately before builds.

---

## 12. License
Recommended license: **MIT License** (see [docs/GITHUB_LAUNCH_KIT.md](docs/GITHUB_LAUNCH_KIT.md)).

# TracePilot — Phase 6D Live AI Public Demo Report

**Isolated Demo Origin:** `http://127.0.0.1:8090` (project: `tracepilot-demo`)  
**Existing Quick Tunnel URL:** `https://lenders-manufactured-eastern-bare.trycloudflare.com` *(not restarted — currently experiencing upstream QUIC reconnect errors; see Limitations)*  
**Verdict:** **`PASS (LOCAL DEMO LIVE AI)` / `PARTIAL (QUICK TUNNEL RECONNECTING)`**  
**Paid Billing:** **$0.00** (reuses existing free-tier Groq key + local Ollama with strict SQL-backed quotas)

---

## 1. Provider Pre-Check & Quota Rules

- **Groq:** Existing key securely copied from `.env` → gitignored `.env.demo` (`DEMO_GROQ_API_KEY`, `56` chars; never printed or committed). `GET /openai/v1/models` returned **`200 OK`**, `openai/gpt-oss-20b` confirmed available. *(Note: Groq's `/models` endpoint does not expose `x-ratelimit-*` headers.)*
- **Ollama:** `http://localhost:11434/api/tags` returned **`200 OK`** (`llama3.2:latest`, `qwen3:1.7b`, `nomic-embed-text:latest`).
- **Server-side SQL-backed quotas** ([demo_quota.py](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/backend/app/demo_quota.py)):
  - `DEMO_AI_MAX_CALLS_PER_GUEST = 6` real `groq`/`ollama` provider calls per guest per UTC day.
  - `DEMO_AI_MAX_CALLS_GLOBAL_PER_DAY = 40` real `groq`/`ollama` provider calls across ALL demo guests per UTC day.
  - Counts **actual** provider calls persisted in `provider_metrics` (including `Compare Both` pairs, chatbot variants, retries, and fallbacks).
  - Double-guarded in both FastAPI (`cases.py`: `POST /cases`, `POST /cases/{id}/analyze`, `POST /cases/{id}/questions`) **and** worker (`pipeline.py`).
  - Partial exhaustion (`compare` with `1` call remaining) degrades cleanly to `ollama`; full exhaustion (`0` remaining) falls back cleanly to deterministic `rules_only` with no `500` error.

---

## 2. Actual Live Verification Results ([verify_p6d_live_ai.py](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/tests/e2e/verify_p6d_live_ai.py))

| Check | Status | Measured Result |
| --- | :---: | --- |
| **Live `GET /api/v1/ai/status`** | **`PASS`** | `ai_enabled: true`, `ollama_reachable: true` (`llama3.2`), `groq_enabled: true`, `groq_reachable: true` (`openai/gpt-oss-20b`), `rag_ready: true` (`24` chunks). |
| **Live `Compare Both` (`INC-042-83E586`)** | **`PASS`** | `state: completed`, `classification: rate_limit`, `mode: assisted`, `fallback_reason: null`, **`9` LangGraph agents**, `anomaly_severity: Critical` (`iforest-v1.2.0`).<br>• **Groq (`openai/gpt-oss-20b`):** `verified: true`, **`2,140.49 ms`**, `2,045` tok, `error: null`<br>• **Ollama (`llama3.2`):** `verified: true`, **`27,881.16 ms`**, `852` tok, `error: null` |
| **Live AI Chatbot (`auto` → Groq)** | **`PASS`** | `200 OK`, `provider: groq`, `model: openai/gpt-oss-20b`, **`1,034.56 ms`**, cited **`["E01", "E02", "E03"]`** & **`["R01:v1:s1", "R01:v1:s2"]`**. |
| **Exact Quota Accounting** | **`PASS`** | Before: `guest 0/6`, `global 0/40` → After `Compare Both` (2) + Chatbot (1): **`guest 3/6` (`3` left), `global 3/40` (`37` left)**. |
| **Secret Leak Check** | **`PASS`** | `secret_leaked: false` across `/ai/status`, report, and chatbot responses; `.env.demo` verified gitignored. |
| **All `403` Security Blocks Preserved** | **`PASS`** | `register: 403`, `password_login: 403`, `monitoring: 403`, `rag_reindex: 403`, `private_upload: 403`. |
| **Automated Regression Suite** | **`PASS`** | **`93 / 93` PASS** (`14/14` `tracepilot_dual.test_router` + `79/79` `tests/`, including new [test_phase6d_demo_quota.py](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/tests/test_phase6d_demo_quota.py)). |
| **Demo Container Health & Isolation** | **`PASS`** | `tracepilot-demo-api` (`healthy`, internal `8000`), `tracepilot-demo-worker` (`healthy`), `tracepilot-demo-mysql` (`healthy`, internal `3306`, untouched), `tracepilot-demo-frontend` (`127.0.0.1:8090`). Private stack untouched. |
| **Cloudflare Quick Tunnel URL** | **`DEGRADED`** | Kept running without restart (`task-1625`), but currently returning `ConnectError` / `530` due to upstream QUIC errors (`control stream encountered a failure while serving`) on this network. |

---

## 3. Files Created / Modified in Phase 6D
- **Created:** `backend/app/demo_quota.py`, `tests/test_phase6d_demo_quota.py`, `tests/e2e/verify_p6d_live_ai.py`, `PHASE_6D_LIVE_AI_REPORT.md`
- **Modified:** `backend/app/config.py`, `backend/app/routes/ai.py`, `backend/app/routes/cases.py`, `worker/app_worker/pipeline.py`, `frontend/src/App.tsx`, `frontend/src/pages/WorkspacePage.tsx`, `frontend/src/pages/NewInvestigationPage.tsx`, `docker-compose.demo.yml`

---

## 4. Honest Remaining Limitations & Tunnel Recovery Tip
1. **Cloudflare Quick Tunnel QUIC drop:** Because `cloudflared` was not restarted (preserving the URL per request), `https://lenders-manufactured-eastern-bare.trycloudflare.com` is currently retrying QUIC after `control stream encountered a failure while serving`. If it does not auto-recover, restart `cloudflared` with HTTP/2 fallback (which will issue a **new** URL — then update `DEMO_PUBLIC_ORIGIN` in `.env.demo` and run `docker compose -f docker-compose.demo.yml --env-file .env.demo up -d --no-deps api`):
   ```powershell
   Get-Process cloudflared -ErrorAction SilentlyContinue | Stop-Process -Force
   cloudflared tunnel --no-autoupdate --protocol http2 --url http://127.0.0.1:8090
   ```
2. **RAG source on `INC-042`:** Demo `Compare Both` used `exact_class_lookup` fallback for `R01:v1:s1..s3` while ChromaDB remained `ready: true` (`24` chunks) — still 100% grounded and verified.
3. **Groq free-tier external limits:** Groq's own RPM/TPD free-tier limits still apply independently of TracePilot's `6/guest`, `40/day` SQL quota.
4. **Ollama latency:** Local `llama3.2` took `27.88 s` inside `Compare Both` (just below the `30 s` timeout).
5. **Local branch state:** Phase 6C & 6D changes remain uncommitted on `phase6-ui-polish` — nothing pushed to GitHub, no volumes deleted, no paid billing enabled.

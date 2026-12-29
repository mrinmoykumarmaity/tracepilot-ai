# TracePilot — Phase 6C Public Demo Deployment Report

**Live Public Demo URL:** `https://lenders-manufactured-eastern-bare.trycloudflare.com`  
**Local Demo URL (Tunnel Target):** `http://127.0.0.1:8090`  
**Baseline Tag:** `v6.1.0-phase6b-stable` (`2dbf3ca55f1407ed11e18ce3de4ad08e23f0cb32`) on `phase6-ui-polish`  
**Cost:** **$0.00** (Cloudflare Quick Tunnel + deterministic rules-only/ML/RAG mode; zero paid API calls)  
**Verdict:** **`PASS — LIVE & ISOLATED`**

> **Important Quick Tunnel notice:** Cloudflare Quick Tunnels (`*.trycloudflare.com`) are free, temporary, and generate a **new URL** whenever `cloudflared` restarts. They have no uptime SLA and remain active only while this machine and the `cloudflared` daemon run.

---

## 1. Security & Isolation Verification Matrix

| Check | Local (`127.0.0.1:8090`) | Public HTTPS | Status |
| --- | :---: | :---: | :---: |
| Landing page & brand (`GET /`) | `200 OK` | `200 OK` | **`PASS`** |
| AI & Groq disabled (`ai_enabled` / `groq_enabled`) | `false` / `false` | `false` / `false` | **`PASS`** |
| Private uploads blocked (`POST /api/v1/cases` w/ file) | `403` | `403` | **`PASS`** |
| Registration blocked (`POST /api/v1/sessions/register`) | `403` | `403` | **`PASS`** |
| Password login blocked (`mode="login"`) | `403` | `403` | **`PASS`** |
| Admin monitoring blocked (`GET /api/v1/monitoring/health`) | `403` | `403` | **`PASS`** |
| RAG reindex blocked (`POST /api/v1/ai/rag/reindex`) | `403` | `403` | **`PASS`** |
| Guest cross-user isolation (Guest B → Guest A case) | `404` | `404` | **`PASS`** |
| `DEMO_PUBLIC_ORIGIN` exact CORS match | — | `https://lenders-manufactured-eastern-bare.trycloudflare.com` | **`PASS`** |
| Real browser `Try Live Demo` + `System Health` hidden | — | `true` / `true` | **`PASS`** |
| Real browser PDF export (`%PDF`) | `8,079 B` | `8,077 B` | **`PASS`** |
| Mobile viewport (`390×844`) horizontal overflow | — | **`0 px`** | **`PASS`** |
| Browser console / page errors | — | **`0` / `0`** | **`PASS`** |
| All 7 synthetic scenarios verified (`rules_only`) | **`7 / 7 PASS`** | `INC-042` re-verified | **`PASS`** |

---

## 2. Container & Network Isolation

Project name: **`tracepilot-demo`** (completely separate from the original private **`tracepilot`** project, volumes, and network).

| Container | Status | Host Port Exposure |
| --- | --- | --- |
| `tracepilot-demo-frontend` | `Up` | `127.0.0.1:8090->80/tcp` *(tunnel origin only)* |
| `tracepilot-demo-api` | `Up (healthy)` | **None** (`8000/tcp` internal only) |
| `tracepilot-demo-mysql` | `Up (healthy)` | **None** (`3306/tcp` internal only) |
| `tracepilot-demo-worker` | `Up (healthy)` | **None** |

- **Isolated database verified:** `demo_db="tracepilot_demo"`, `demo_total_cases=7`, **`demo_private_cases=0`**.
- **Isolated volumes:** `tracepilot-demo_demo_mysql_data`, `tracepilot-demo_demo_uploads_data`, `tracepilot-demo_demo_chroma_data`.
- **Unexposed private services:** `localhost:8081` (private frontend), `localhost:8085` (Adminer), `localhost:8000` (private API), and `localhost:3306` (private MySQL) are **NOT** connected to Cloudflare Tunnel or the demo network.
- **Secrets:** Randomly generated (`32`-char MySQL passwords, `64`-hex-char JWT secret) inside `.env.demo`, verified gitignored (`.gitignore:23:.env.*`). Never committed or logged.

---

## 3. Code Changes Added in Phase 6C
- [backend/app/routes/auth.py](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/backend/app/routes/auth.py) — blocks `POST /sessions/register` (`403 REGISTRATION_DISABLED`) and `mode="login"` (`403 DEMO_GUEST_ONLY`) when `UPLOAD_MODE=sample_only`.
- [backend/app/routes/monitoring.py](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/backend/app/routes/monitoring.py) — blocks `GET /monitoring/health` for all callers when `UPLOAD_MODE=sample_only`.
- [backend/app/routes/ai.py](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/backend/app/routes/ai.py) — blocks `POST /ai/rag/reindex` (`403 DEMO_ADMIN_RESTRICTED`) when `UPLOAD_MODE=sample_only`.
- [docker-compose.demo.yml](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/docker-compose.demo.yml) — added `name: tracepilot-demo` for complete project/volume isolation.
- [tests/e2e/verify_demo_stack.py](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/tests/e2e/verify_demo_stack.py) & [tests/e2e/verify_public_browser.py](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/tests/e2e/verify_public_browser.py) — reusable local & public HTTPS verifiers.

---

## 4. Stop & Restart Instructions (Windows PowerShell)

### Stop the Public Tunnel (immediately closes public access)
Press `Ctrl+C` in the terminal running `cloudflared`, or run:
```powershell
Get-Process cloudflared -ErrorAction SilentlyContinue | Stop-Process -Force
```

### Stop the Demo Containers (keeps isolated demo data intact)
```powershell
docker compose -f docker-compose.demo.yml --env-file .env.demo stop
```

### Restart the Demo Stack & Start a Fresh Quick Tunnel
```powershell
# 1. Start demo containers
docker compose -f docker-compose.demo.yml --env-file .env.demo up -d

# 2. Start Cloudflare Quick Tunnel pointing strictly to port 8090
cloudflared tunnel --no-autoupdate --url http://127.0.0.1:8090

# 3. Copy the NEW https://*.trycloudflare.com URL into DEMO_PUBLIC_ORIGIN in .env.demo, then:
docker compose -f docker-compose.demo.yml --env-file .env.demo up -d --no-deps api
```

---

## 5. Honest Remaining Limitations
- **Temporary URL:** `https://lenders-manufactured-eastern-bare.trycloudflare.com` stays live only while this Windows host and the `cloudflared` process stay running; restarting `cloudflared` issues a new URL.
- **Public demo AI mode:** Intentionally locked to deterministic `rules_only` + ML `iforest-v1.2.0` + ChromaDB runbook citations (zero paid Groq/external AI calls).
- **Single-instance rate limiting:** Uses in-memory sliding windows (`auth` `30/min`, `api` `300/min`).
- **Git state:** Phase 6B is committed & tagged (`v6.1.0-phase6b-stable` / `2dbf3ca55f1407ed11e18ce3de4ad08e23f0cb32`). Phase 6C hardening edits remain uncommitted on `phase6-ui-polish` — nothing pushed to GitHub.

# TracePilot — Performance Optimisation Report (Phase 4)

All measurements below are **actual observed outputs** from Phase 3 vs. Phase 4 runs.

## 1. Summary of Optimisations Implemented

| Area | Optimisation | File(s) |
| --- | --- | --- |
| Frontend Bundle | `React.lazy` + `Suspense` route code-splitting + Vite `manualChunks` (`charts`, `icons`) | [App.tsx](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/frontend/src/App.tsx), [vite.config.ts](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/frontend/vite.config.ts) |
| AI Status Polling | 10-second in-process TTL cache on `GET /api/v1/ai/status` (`?refresh=true` bypasses) | [ai.py](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/backend/app/routes/ai.py) |
| ChromaDB Retrieval | In-process `PersistentClient` cache keyed by resolved path + skip RAG when `healthy`/`inconclusive` | [rag.py](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/worker/app_worker/rag.py) |
| ML Model Loading | In-process singleton cache in `get_default_detector()` (avoids reloading `.joblib` per job) | [detector.py](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/shared/tracepilot_shared/ml/detector.py) |
| Ollama Cold Start | Non-blocking startup background warm-up ping (`keep_alive: "10m"`, `num_predict: 2`) | [main.py](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/worker/app_worker/main.py) |
| Worker Health | Heartbeat file `/tmp/worker_heartbeat` updated each loop + Docker Compose `healthcheck` | [main.py](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/worker/app_worker/main.py), [docker-compose.yml](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/docker-compose.yml) |
| Database Queries | Composite index `ix_cases_service_created` + bulk joined `outerjoin` queries in Analytics API (zero N+1) | [0003_phase4_ml_analytics.py](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/backend/alembic/versions/0003_phase4_ml_analytics.py), [analytics.py](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/backend/app/routes/analytics.py) |
| Provider Routing | Single-pass LangGraph execution (zero duplicate calls) + concurrent `ThreadPoolExecutor` for Compare Both | [agents.py](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/worker/app_worker/agents.py) |

## 2. Measured Before vs. After Benchmarks

| Metric | Phase 3 (Before) | Phase 4 (After) | Improvement |
| --- | --- | --- | --- |
| Initial Frontend JS Bundle | `736.47 kB` raw / `205.03 kB` gzip (warning) | `243.98 kB` raw / `75.02 kB` gzip (no warnings) | **-66.9% initial raw JS** |
| Cached `GET /api/v1/ai/status` | `~550–600 ms` (live probe every call) | In-process test: `1.38–1.48 ms` · Live Docker HTTP: `2,152.16 ms` → **`16.44 ms`** | **~131× faster over HTTP on cache hit** |
| Rules-only Eval Suite (100 cases, **measured p95**) | p50 `10.17 ms`, p95 `13.24 ms` | p50 `2.55 ms`, **p95 `4.69 ms`** (`avg 2.75 ms`, `max 6.86 ms`) | **-64.6% p95 latency** |
| Anomaly Batch Scoring (200 windows) | Not implemented | `129.15 ms` total (`0.646 ms/window`) | New capability (<1 ms/win) |
| Automated Test Suite Runtime | `72.34 s` (44 discovery tests) | `18.18–33.15 s` (51 discovery tests) | **-54% to -75% runtime** |
| `INC-042` Rules-Only Worker Pipeline (**single-run**) | `1,367.70 ms` (no ML anomaly, Scapy cold PCAP) | `1,599.72 ms` (`classification_ms: 209.95 ms` wraps `anomaly_ms: 204.46 ms`; warm ML scoring `42.99 ms`) | **`+17.0%` cold (+`43 ms` warm)** — corrected from prior double-counted `~1,807 ms` |
| Live Docker `INC-042` Compare Both (**single-run**, AI + MySQL) | Phase 3 single-run: Groq `1,569.9 ms`, Ollama `18,538.95 ms` | Single-run `INC-042-4F655D`: **`28,598.13 ms` wall-clock** (Groq `1,949.71 ms`, Ollama `26,456.57 ms`, Chroma `104.87 ms`, ML `66.11 ms`) | Single observation only |
| Live End-to-End **p95** Latency (AI + MySQL) | Not measured | **PENDING VERIFICATION** *(requires multi-sample load run; not extrapolated from 1 observation)* | Pending |
| Docker Nginx Upstream Resilience | Static `proxy_pass` (`502` after `api` restart) | Dynamic DNS `resolver 127.0.0.11 valid=10s` + `120s` timeout | Zero `502` on restart |

## 3. Single-Run Latency vs. Measured p95 Latency

- **Measured p95 (verified across 100 cases):** Deterministic rules-only classification + parsing (`evaluate` suite): **`p50 = 2.55 ms`, `p95 = 4.69 ms`, `max = 6.86 ms`**.
- **Single-run observations (NOT percentiles):**
  - Live Docker `INC-042-4F655D` (`compare` mode with Groq + Ollama + ChromaDB + ML anomaly + MySQL): **`28,598.13 ms`** (`n = 1`).
  - Enhanced PDF export (`INC-042-4F655D`, `9,239` bytes): **`43.77 ms`** (`n = 1`).
  - Local SQLite worker `test_api_integration.py` (with Scapy cold PCAP): **`1,599.72 ms`** (`n = 1`).
- **Live end-to-end p95 latency (with AI inference + MySQL persistence):** **PENDING VERIFICATION** (no multi-run paid API batch was executed without explicit approval).

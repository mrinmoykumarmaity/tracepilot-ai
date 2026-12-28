# TracePilot — Phase 5.1 Final Acceptance Report

**Branch:** `phase5.1-validation` (created from `v5.0.0-phase5-stable` / `6606652`)  
**Verdict:** **`PASS`** *(with explicitly documented `PENDING` / single-instance limitations below)*  
**External Paid API Policy:** Zero paid Groq batch evaluations executed.

---

## 1. Requirement-by-Requirement Results

| # | Area | Status | Evidence (Mocked vs. Live Distinguished) |
| --- | --- | :---: | --- |
| 1 | **Test Coverage (`>= 90%`)** | **`PASS`** | **`92%` overall** (`4,212` stmts, `353` missed). Actual `--omit` exclusions: `*/__init__.py` (package markers), `*/seed.py` (one-shot DB seed helper), `*/worker/app_worker/main.py` (infinite daemon loop). Up from `84%` in Phase 5; zero functional modules excluded. |
| 2 | **All Existing + New Tests** | **`PASS`** | **`89 / 89` PASS** (`14/14` `tracepilot_dual.test_router` + `75/75` `tests/`, including new `tests/test_phase5_1_coverage.py`). External AI mocked in unit tests. |
| 3 | **Ollama Latency Optimisation** | **`PASS`** | **Direct HTTP `/api/generate` (`benchmark_ollama.py`, `llama3.2`):** cold start (`n=1`) **`27.01 s`** (`590` tok); **4-run warm steady-state (`n=4`)** `avg 17.13 s`, `p50 15.86 s`, `p95 20.36 s`, `p99 20.97 s`, `0.0%` error *(excludes parse/ML/RAG/DB; not directly apples-to-apples with Phase 5 full-pipeline `31.38 s` historical `p95`)*. **Full Docker `INC-042-9023FA` (`n=1`):** `24.59 s` wall / **`21.55 s` AI** (down `18.6%` vs Phase 5 `26.46 s` adapter run). |
| 4 | **Compare Both Live `p95`** | **`PENDING`** | Explicitly **not** extrapolated from single runs; zero paid Groq batch evaluations executed. |
| 5 | **Cross-Container Worker Heartbeat** | **`PASS`** | **Live Docker:** shared `<private_storage_dir>/.worker_heartbeat` on `tracepilot_uploads_data` volume. `GET /api/v1/monitoring/health` returned `worker.source="shared_heartbeat"`, `healthy=true`. Fixed `_heartbeat_loop` in `worker/app_worker/main.py` so active jobs also refresh `.worker_heartbeat` every `5 s` (previously observed `28.0 s` mid-job). |
| 6 | **Worker Reliability & Recovery** | **`PASS`** | **Unit/SQLite tests:** lease expiry, `JOB_DEADLINE_EXCEEDED`, `LEASE_RETRY_EXHAUSTED`, mocked MySQL `SKIP LOCKED` claim branch, duplicate report rejection, wrong-token publish/fail rejection, `compute_backoff_seconds` (`2s → 4s → 15s cap`). |
| 7 | **Independent ML Validation** | **`PASS`** | **Fresh unused seed `91827364`** (`ml_data/independent_validation_v2.csv`, `270` windows × `9` categories, frozen models, no tuning on test set): `iforest-v1.1.0` = `82.59%` acc / `0.8934` F1 / `56.67%` FPR vs **`iforest-v1.2.0` = `95.19%` acc / `1.0000` prec / `0.9381` rec / `0.9681` F1 / `0.00%` FPR**. |
| 8 | **Infrastructure & Disk Separation** | **`PASS`** | **Live Docker:** all 4 containers `healthy`/`running`. MySQL `8.4.13` (`0003_phase4_ml_analytics`), `7` cases / `7` reports / `7` jobs / `3` anomaly rows persisted across rebuild. ChromaDB `24` chunks (`ollama:nomic-embed-text`). Host Windows `C:` = **`23.25 GiB` free** vs Docker VM = **`435.80 GB` free** (`disk.scope="container_vm_filesystem"`). |
| 9 | **SQLite Standalone Compatibility** | **`PASS`** | Verified across the full `75`-test SQLite backend/worker suite with isolated temp databases and Chroma paths. |
| 10 | **Rate Limiting & Single-Instance Note** | **`PASS`** | Unit-verified `HTTP 429` + `Retry-After` (`auth` `30/min`, `api` `300/min`). In-memory store documented in `PRODUCTION_CHECKLIST.md` as single-instance; Redis required before horizontal API scaling. |
| 11 | **Frontend TS & Production Build** | **`PASS`** | `tsc --noEmit`: `0` errors. Vite `6.4.6` built in `8.13 s` (`index.js` `244.42 kB` raw / `75.14 kB` gzip). |
| 12 | **Playwright Desktop & Mobile E2E** | **`PASS`** | **Live Docker (`http://localhost:8081`):** registration, workspace, AI/RAG settings, semantic search (`R01:v1:s2`), `INC-042` (`compare`), minute filter, E02 inspection, chatbot (`2` persisted messages), PDF download (`9,171 B`), private JSONL upload (Ollama-only lock verified), Analytics, System Health, delete flow, **`0 px` mobile overflow** on all pages, **`0` console errors**, **`0` page errors**. |

---

## 2. Coverage Before vs. After (Key Modules)

| Module | Phase 5 | Phase 5.1 | Delta |
| --- | ---: | ---: | ---: |
| `worker/app_worker/ai_workflow.py` | `67%` | **`98%`** | `+31%` |
| `backend/app/queue.py` | `68%` | **`96%`** | `+28%` |
| `shared/tracepilot_shared/parser_log.py` | `79%` | **`95%`** | `+16%` |
| `worker/app_worker/agents.py` | `79%` | **`91%`** | `+12%` |
| `backend/app/routes/monitoring.py` | `77%` | **`88%`** | `+11%` |
| `shared/tracepilot_shared/parser_pcap.py` | `73%` | **`88%`** | `+15%` |
| `shared/tracepilot_shared/ml/experiments.py` | `0%` | **`87%`** | `+87%` |
| **Overall (`4,212` statements)** | **`84%`** | **`92%`** | **`+8%`** |

---

## 3. Files Created / Modified in Phase 5.1

- **Modified:** `worker/app_worker/main.py`, `backend/app/routes/monitoring.py`, `worker/app_worker/ai_workflow.py`, `PERFORMANCE_REPORT.md`, `MODEL_EVALUATION.md`, `PRODUCTION_CHECKLIST.md`
- **Created:** `evaluation/independent_ml_eval.py`, `evaluation/independent_ml_validation.json`, `ml_data/independent_validation_v2.csv`, `evaluation/benchmark_ollama.py`, `evaluation/ollama_benchmark.json`, `tests/test_phase5_1_coverage.py`, `TESTING.md`, `PHASE_5_1_ACCEPTANCE_REPORT.md`

---

## 4. Remaining Limitations & Honest Caveats
1. **Compare Both live multi-run `p95`:** **`PENDING`** (no paid Groq batch evaluations executed).
2. **Workload & sample-size caveat:** Direct `/api/generate` warm benchmark covers **`n=4` runs** (`p95 = 20.36 s`; cold start `27.01 s`) and excludes parsing, ML scoring, ChromaDB retrieval, queue wait, and MySQL persistence — not directly comparable to Phase 5's `31.38 s` full-pipeline `p95`. End-to-end Docker Ollama multi-run `p95` remains uncollected (`n=1` measured: `24.59 s` wall / `21.55 s` AI).
3. **Synthetic ML & DNS detection limitation:** All ML evaluations use **synthetic** datasets; real production requires service-specific healthy baseline collection. On the independent `270`-window set (seed `91827364`), **`dns_failures` was detected on only `20 / 30` windows (`66.7%`, `10` missed)** alongside `3 / 30` missed `high_latency` windows (`FNR = 6.19%`).
4. **Actual coverage exclusions:** `--omit="*/__init__.py,*/seed.py,*/worker/app_worker/main.py"` (package markers, one-shot seed script, infinite worker daemon loop). All functional API, queue, parser, ML, experiment, and AI workflow modules are included in the reported `92%`.
5. **In-memory rate limiting:** Effective for single-replica API deployments; migrate to Redis/gateway before multi-replica scaling.
6. **Local branch only:** Checkpoint remains on local branch `phase5.1-validation` (`v5.1.0-phase5.1-stable`) — no push to GitHub, no merge to `main`, no overwritten tags, no Phase 6 started.

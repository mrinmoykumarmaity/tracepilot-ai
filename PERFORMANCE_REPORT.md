# TracePilot — Performance & Load Benchmark Report (Updated Phase 5.1)

All numbers below are **actual measured outputs** from [benchmark_perf.py](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/evaluation/benchmark_perf.py), [benchmark_ollama.py](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/evaluation/benchmark_ollama.py), and live Docker runs. Raw JSONs: [perf_benchmarks.json](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/evaluation/perf_benchmarks.json), [ollama_benchmark.json](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/evaluation/ollama_benchmark.json). **Zero paid Groq batch evaluations were executed.**

---

## 1. Local Deterministic Repeatable Benchmarks (Phase 5 Baseline, Preserved)

| Benchmark | Sample Size (`n`) | Avg | p50 | p95 | p99 | Max | Throughput / Extra | Error Rate |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: |
| **Rules-only** (parse + classify)* | `100` | `17.45 ms` | `17.03 ms` | **`28.81 ms`** | `31.22 ms` | `36.34 ms` | `57.3 cases/s` · CPU `1.67 s` · Peak mem `0.35 MB` | `0.0%` |
| **Rules + ML `iforest-v1.2.0`** * | `100` | `243.64 ms` | `225.16 ms` | **`365.47 ms`** | `418.32 ms` | `423.53 ms` | `4.1 cases/s` · CPU `22.39 s` · Peak mem `0.38 MB` | `0.0%` |
| **PDF generation** (`INC-042`, `6,664 B`) | `20` | `29.64 ms` | `25.90 ms` | **`39.73 ms`** | `79.54 ms` | `89.49 ms` | Vector anomaly timeline chart included | `0.0%` |
| **API `GET /health`** (SQLite TestClient) | `50` | `6.09 ms` | `5.30 ms` | **`7.59 ms`** | `24.29 ms` | `40.09 ms` | Full security headers + JSON log middleware | `0.0%` |
| **Evaluation suite** (no `tracemalloc`) | `100` | `2.39 ms` | `2.38 ms` | **`3.26 ms`** | — | `3.94 ms` | `280/280` valid citations | `0.0%` |
| **Concurrent Queue Claim** | `8 threads` | — | — | — | — | — | `1` queued job → **`1` winner** (`duplicate_claim_prevented: true`) | `0.0%` |

\* Measured under Python `tracemalloc` instrumentation (adds allocation tracking overhead).

---

## 2. Phase 5.1 Local Ollama Optimisation (`llama3.2`)

### What Changed
In [ai_workflow.py](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/worker/app_worker/ai_workflow.py):
- Compacted prompt JSON serialization (`separators=(",", ":")`), truncated evidence summaries to `280` chars, and runbook excerpts to `heading: 80` / `text: 260`.
- Bounded Ollama generation options to `{"temperature": 0.1, "num_predict": 260, "num_ctx": 1536}` while keeping `keep_alive: "10m"`, strict JSON format, and full evidence/runbook verification.

### Before vs. After (Cold Start vs. Warm Steady-State Separated)

| Measurement | Workload Scope | Sample Size (`n`) | Cold Start | Avg | p50 | p95 | p99 | Tokens (avg) | Error Rate |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Before (Phase 5 Docker history)** | Full end-to-end Docker worker pipeline (`parse + classify + ML + RAG + AI + DB`) | `7–9` jobs | — | `23.55 s` | `20.73 s` | **`31.38 s`** | — | — | `0.0%` |
| **Before (Phase 5 single `compare` run)** | Ollama adapter latency inside one Docker `compare` investigation | `n=1` | — | `26.46 s` | — | — | — | — | `0.0%` |
| **After — Ollama Cold Start** (`benchmark_ollama.py`) | **Direct HTTP `/api/generate` only** (excludes parse, ML, RAG, DB, queue wait) | **`n=1`** | **`27.01 s`** | — | — | — | — | `590` (`415` in / `175` out) | `0.0%` |
| **After — Ollama Warm Steady-State** (`benchmark_ollama.py`) | **Direct HTTP `/api/generate` only** (excludes parse, ML, RAG, DB, queue wait) | **`n=4`** | — | **`17.13 s`** | **`15.86 s`** | **`20.36 s`** | **`20.97 s`** | `573.5` | **`0.0%`** |
| **After — Live Docker `INC-042-9023FA`** | Full end-to-end Docker worker pipeline (`ollama` mode, single run) | **`n=1`** | — | `24.59 s` wall (`21.55 s` AI) | — | — | — | — | `0.0%` |

- Warm raw latencies (`n=4` direct `/api/generate` runs): `[21,120.65 ms, 16,029.78 ms, 15,691.57 ms, 15,678.46 ms]` (`4/4` valid JSON).
- **Important workload distinction (do not compare directly without context):**
  - The **`20.36 s` warm `p95`** measures **direct Ollama `/api/generate` inference only** across `n=4` warm runs — it does **not** include queue wait, parsing, ML scoring, ChromaDB retrieval, or MySQL persistence, so it is **not** strictly apples-to-apples against the Phase 5 full-pipeline `31.38 s` historical `p95`.
  - The closest apples-to-apples live AI comparison is **Ollama adapter inference inside Docker**: **`26.46 s` (`n=1` before) → `21.55 s` (`n=1` after, `-18.6%`)**.
  - A full end-to-end Docker **Ollama-only** multi-run `p95` has not yet been re-collected across `>= 10` jobs.
- **Honest status on remaining targets:**
  - Warm Ollama benchmark sample size is small (**`n=4`**); cold start remains **`27.01 s`** due to model load into RAM/VRAM.
  - **Compare Both live multi-run `p95`:** **PENDING** *(zero paid Groq batch evaluations executed)*.

---

## 3. Infrastructure & Frontend Measurements
- **Frontend bundle (Vite 6.4.6):** Initial entry `index-ebDCWADo.js` **`244.42 kB` raw / `75.14 kB` gzip** (`AnalyticsPage` `22.74 kB`, `SystemHealthPage` `12.18 kB`, `CaseDetailPage` `42.56 kB`). Build time: **`8.13 s`**.
- **MySQL 8.4.13 live ping latency** (`GET /api/v1/monitoring/health`): **`2.12–3.23 ms`**.
- **Nested stage timing:** Non-overlapping `classification_ms` + `anomaly_ms` + explicit `total_ms` preserved.

# TracePilot — Performance & Load Benchmark Report (Updated Phase 5)

All numbers below are **actual measured outputs** from [benchmark_perf.py](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/evaluation/benchmark_perf.py) (raw JSON: [perf_benchmarks.json](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/evaluation/perf_benchmarks.json)). **Zero paid Groq batch evaluations were executed.**

## 1. Local Repeatable Benchmarks (Phase 5)

| Benchmark | Sample Size (`n`) | Avg | p50 | p95 | p99 | Max | Throughput / Extra | Error Rate |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: |
| **Rules-only** (parse + classify)* | `100` | `17.45 ms` | `17.03 ms` | **`28.81 ms`** | `31.22 ms` | `36.34 ms` | `57.3 cases/s` · CPU `1.67 s` · Peak mem `0.35 MB` | `0.0%` |
| **Rules + ML `iforest-v1.2.0`** * | `100` | `243.64 ms` | `225.16 ms` | **`365.47 ms`** | `418.32 ms` | `423.53 ms` | `4.1 cases/s` · CPU `22.39 s` · Peak mem `0.38 MB` | `0.0%` |
| **PDF generation** (`INC-042`, `6,664 B`) | `20` | `29.64 ms` | `25.90 ms` | **`39.73 ms`** | `79.54 ms` | `89.49 ms` | Vector anomaly timeline chart included | `0.0%` |
| **API `GET /health`** (SQLite TestClient) | `50` | `6.09 ms` | `5.30 ms` | **`7.59 ms`** | `24.29 ms` | `40.09 ms` | Full security headers + JSON log middleware | `0.0%` |
| **Evaluation suite** (no `tracemalloc`) | `100` | `2.39 ms` | `2.38 ms` | **`3.26 ms`** | — | `3.94 ms` | `280/280` valid citations | `0.0%` |
| **Concurrent Queue Claim** | `8 threads` | — | — | — | — | — | `1` queued job → **`1` winner** (`duplicate_claim_prevented: true`) | `0.0%` |

\* Measured under Python `tracemalloc` instrumentation (adds allocation tracking overhead).

## 2. Single-Run Live Docker Observations vs. Measured p95

| Path | Measurement Type | Actual Observed Value |
| --- | --- | --- |
| Live Docker `GET /api/v1/ai/status` (fresh → TTL cached) | Single pair (`n=1` each) | `2,152.16 ms` → **`16.44 ms`** (`~131×` faster on cache hit) |
| Live Docker `INC-042-4F655D` (`compare`: Groq + Ollama + Chroma + ML + MySQL) | **Single run (`n=1`)** | **`28,598.13 ms` wall-clock** (`parsing=1,094.25 ms`, `classification=5.59 ms`, `anomaly=66.11 ms`, `retrieval=104.87 ms`, `explanation=26,859.46 ms`: Groq `1,949.71 ms`, Ollama `26,456.57 ms`) |
| Live Docker enhanced PDF (`INC-042-4F655D`, `9,239 B`) | Single run (`n=1`) | `43.77 ms` |
| **Local Ollama-only live `p95`** | Multi-run percentile | **PENDING** *(not extrapolated from single runs)* |
| **Compare Both live `p95` (AI + MySQL)** | Multi-run percentile | **PENDING** *(no paid Groq API batch evaluation executed)* |

## 3. Nested Stage Timing Fix
In Phase 5 (`worker/app_worker/pipeline.py`), `classification_ms` and `anomaly_ms` are now timed **non-overlappingly**, and an explicit `total_ms` key is recorded in `jobs.stage_timings_json`. Verified by `test_worker_backoff_non_overlapping_timings_and_ml_regression` (`sum(stages) == total_ms`).

## 4. Key Optimisations Recap
- Frontend route code-splitting (`React.lazy` + Vite `manualChunks`): initial JS reduced **66.9%** (`736.47 kB` → `244.42 kB` raw / `75.14 kB` gzip; `SystemHealthPage` `12.18 kB`).
- 10s TTL cache on `GET /api/v1/ai/status`.
- Singleton ChromaDB `PersistentClient` cache & ML `AnomalyDetector` cache.
- Background Ollama startup warm-up (`keep_alive: "10m"`).
- Dynamic Nginx Docker DNS resolver (`127.0.0.11 valid=10s`).
- Worker heartbeat file + Docker Compose `healthcheck`.

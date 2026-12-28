# TracePilot Evaluation Suite

This directory contains a reproducible, seeded 100-case benchmark (`seed=20261228`):
- **80 labelled failure cases** (8 failure classes × 10 cases each)
- **10 healthy control cases** (zero failures)
- **10 inconclusive cases** (mixed signals below the 70% dominance threshold or below the 3-failure minimum)

The expected-label manifest is stored separately at `evaluation/answers/manifest.json` and is never read by the worker pipeline.

## Run Commands (Windows PowerShell)

```powershell
.\.venv\Scripts\python.exe evaluation\generate_eval_set.py
.\.venv\Scripts\python.exe evaluation\run_eval.py
```

Results are saved to `evaluation/results.json`.

## Latest Measured Run (Rules-Only, In-Process)

- Failure classification: **80 / 80 (100.0%)**
- Healthy controls: **10 / 10 (0 false alarms)**
- Inconclusive abstentions: **10 / 10**
- Citation validity: **280 / 280 (100.0%)**
- Latency (parser + classifier, rules-only): **p50 10.17 ms | p95 13.24 ms | max 13.77 ms**
- Errors: **0**

> Note: These figures measure the synthetic seeded suite in rules-only mode without an LLM or HTTP/queue overhead. Real-world noisy production logs and AI-assisted latency (with Ollama) should be benchmarked separately.

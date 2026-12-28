# TracePilot — Reproducible Testing Guide (Phase 5.1)

All test suites preserve strict separation between **mocked unit tests** and **live Docker/AI checks**, with zero paid Groq batch evaluations required.

---

## 1. Automated Unit, Integration & Coverage Suite (SQLite + Mocked External AI)

From the repository root in Windows PowerShell:

```powershell
# 1. Dual-router contract tests (14 tests)
.\.venv\Scripts\python.exe -m unittest tracepilot_dual.test_router -v

# 2. Full backend, worker, ML, security, reliability, and Phase 5.1 coverage tests (75 tests)
.\.venv\Scripts\python.exe -m coverage run --source=shared,backend/app,worker/app_worker -m unittest discover -s tests -v

# 3. Statement coverage report (standard omits only: __init__, seed, worker main loop)
.\.venv\Scripts\python.exe -m coverage report -m --omit="*/__init__.py,*/seed.py,*/worker/app_worker/main.py"
```

**Expected Phase 5.1 baseline:** `14/14` + `75/75` (**`89/89` total PASS**), **`92%` overall statement coverage** (`4,212` stmts, `353` miss).

**Actual coverage exclusions (`--omit`):**
- `*/__init__.py` — package marker files
- `*/seed.py` — one-shot database seed helper
- `*/worker/app_worker/main.py` — infinite worker daemon polling loop

All functional API routes, queue logic, parsers, ML training/experiment modules, and AI workflows are included in the reported `92%`.

---

## 2. Independent ML Validation (Frozen Models, Unused Seed)

```powershell
.\.venv\Scripts\python.exe -m evaluation.independent_ml_eval
```

Generates `ml_data/independent_validation_v2.csv` (seed `91827364`, `270` windows across `9` categories) and compares frozen `iforest-v1.1.0` vs `iforest-v1.2.0` into `evaluation/independent_ml_validation.json`. Never tunes thresholds on the evaluation dataset.

---

## 3. Repeatable Local Performance & Ollama Benchmarks

```powershell
# Deterministic rules-only, rules+ML, PDF, API /health, concurrent queue claim (0 paid API calls)
.\.venv\Scripts\python.exe -m evaluation.benchmark_perf

# Local Ollama cold-start (n=1) vs warm steady-state (n=4) JSON benchmark (requires Ollama running locally)
.\.venv\Scripts\python.exe -m evaluation.benchmark_ollama
```

---

## 4. Frontend TypeScript Check & Production Build

```powershell
node frontend\node_modules\typescript\bin\tsc --noEmit -p frontend\tsconfig.json
node frontend\node_modules\vite\bin\vite.js build frontend
```

---

## 5. Docker Stack & Live Acceptance Checks

```powershell
# Check host C: free space first (keep > 10 GiB free before builds)
.\.venv\Scripts\python.exe -c "import shutil; u=shutil.disk_usage('C:/'); print(f'C: free={u.free/1024**3:.2f} GiB')"

# Inspect all four containers
docker compose ps -a

# Verify MySQL 8.4 migration & record persistence (uses container DATABASE_URL, no hardcoded secrets)
docker compose exec -T api python -c "import os; from sqlalchemy import create_engine, text; e=create_engine(os.environ['DATABASE_URL']); c=e.connect(); print('mysql:', c.execute(text('SELECT VERSION()')).scalar()); print('alembic:', c.execute(text('SELECT version_num FROM alembic_version')).scalar()); print('cases:', c.execute(text('SELECT COUNT(*) FROM cases')).scalar()); c.close()"
```

---

## 6. Playwright Desktop & Mobile E2E Tests (Live Stack on `:8081`)

```powershell
$env:TRACEPILOT_BASE_URL = "http://localhost:8081"
.\.venv\Scripts\python.exe tests/e2e/test_playwright_e2e.py
```

Covers workspace, AI & RAG settings, ChromaDB semantic search, registration, `INC-042` (`compare`), minute filtering, evidence inspection, chatbot + DB persistence, real PDF download, private upload Ollama-only lock, Analytics & ML Evaluation, System Health, Case History deletion, and `390x844` mobile overflow checks. Screenshots are saved to `tests/e2e/screenshots/`.

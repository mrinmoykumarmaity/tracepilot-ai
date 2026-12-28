# TracePilot — Phase 4 Implementation Plan

**Phase:** 4 — Machine Learning, Anomaly Detection, Advanced Analytics & Performance Optimisation  
**Baseline Checkpoint:** `v3.0.0-phase3-stable` (`27c261364b31ea073071915537a2dfbabec11432`)  
**Scope Boundary:** Preserve all Phase 3 functionality, MySQL volumes, frontend port `8081`, and API port `8000`. Do not push to GitHub. Do not run paid API batch evaluations. Do not start Phase 5.

## Checklist

1. **Inspection & Planning**
   - Verify Phase 3 Git checkpoint (`v3.0.0-phase3-stable`) and clean working tree.
   - Audit existing `anomaly.py`, ORM models, LangGraph workflow, evaluation suite, PDF generator, and frontend bundle.
   - Document `PHASE_4_PLAN.md` and `ML_ARCHITECTURE.md`.
2. **ML Anomaly Detection Engine (`shared/tracepilot_shared/ml/`)**
   - Install `pandas` alongside `numpy`, `scikit-learn`, and `joblib`.
   - Implement `features.py` (16 engineered features via Pandas + NumPy).
   - Implement `severity.py` (`Low`, `Medium`, `High`, `Critical` transparent rules; scores never reported as probabilities).
   - Implement `datasets.py` (seeded, non-overlapping healthy training, calibration, and held-out evaluation CSVs).
   - Implement `trainer.py` (`StandardScaler` + `IsolationForest`, F1 threshold calibration, versioned joblib persistence + metadata JSON).
   - Implement `detector.py` (in-process cached model loader, pattern detection, evidence-backed explanation, recommendations, `"Baseline unavailable"` fallback).
   - Upgrade `shared/tracepilot_shared/anomaly.py` preserving backward compatibility.
3. **Dataset Generation & Independent Evaluation (`evaluation/`)**
   - Verify 100-case classification suite (8×10 failure classes + 10 healthy + 10 inconclusive, labels isolated in `evaluation/answers/manifest.json`).
   - Expand `evaluation/run_eval.py` to compute accuracy, macro/weighted precision/recall/F1, confusion matrix, FPR, FNR, citation validity, AI fallback rate, avg/p50/p95 latency, plus independent anomaly evaluation.
   - Export both JSON and CSV (`evaluation/results.{json,csv}`, `evaluation/anomaly_results.{json,csv}`).
4. **Database Schema, Migrations & REST API**
   - Add `ml_model_versions`, `anomaly_results`, `anomaly_features`, `evaluation_runs` (Alembic `0003_phase4_ml_analytics.py`, SQLite + MySQL 8.4 compatible).
   - Extend `VerifiedReport` schema with enriched `anomaly_summary` and `historical_comparison`.
   - Add `/api/v1/analytics` endpoints: `overview`, `trends`, `anomalies`, `evaluation`, `provider-performance`, `historical-comparison/{case_id}`, `models`.
5. **LangGraph Anomaly Node & Performance Optimisation**
   - Add `Anomaly Detection Agent` node into `worker/app_worker/agents.py` (preserving all 8 Phase 3 agents).
   - Persist `anomaly_results` & `anomaly_features` in `worker/app_worker/pipeline.py`.
   - Optimise: Ollama startup warm-up (`keep_alive="10m"`), in-process ML model cache, ChromaDB client cache, skip RAG for `healthy`/`inconclusive`, 10s TTL cache on `/api/v1/ai/status`, worker heartbeat healthcheck in `docker-compose.yml`, frontend `React.lazy` + Vite `manualChunks`.
6. **Analytics Dashboard & Enhanced PDF**
   - Build `frontend/src/pages/AnalyticsPage.tsx` with Recharts (Area, Line, Bar, Donut, Heatmap, Confusion Matrix, Interactive Anomaly Timeline, Historical Comparison, Provider Comparison, Model Evaluation) + filters (date range, service, severity, incident type).
   - Surface severity badge, model version, anomaly explanation, and historical comparison on `CaseDetailPage.tsx`.
   - Upgrade `shared/tracepilot_shared/pdf_report.py` with Anomaly Summary, Severity, Statistical Analysis, Vector Anomaly Timeline Chart, Historical Comparison, Model Version, Recommendations, Limitations.
7. **Verification & Documentation**
   - Preserve and rerun all 58 Phase 3 tests + add Phase 4 tests (ML, invalid data, missing baseline, leakage check, analytics API, isolation, migrations, PDF, performance).
   - Target coverage ≥ 85%, classification accuracy ≥ 85%, P95 latency < 30s, 100% valid citations (honest actuals only).
   - Rebuild/migrate Docker stack, run live acceptance + Playwright E2E (including Analytics page desktop & mobile).
   - Deliver `DATASET_DOCUMENTATION.md`, `MODEL_EVALUATION.md`, `PERFORMANCE_REPORT.md`, `PHASE_4_STATUS.md`, `FINAL_PHASE_4_REPORT.md`, and updated `README.md`.

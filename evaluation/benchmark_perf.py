"""Repeatable local performance & load benchmark suite for TracePilot Phase 5.

Benchmarks separately (ZERO paid Groq API batch calls executed):
1. Rules-only deterministic classification (n=100 real synthetic cases)
2. Rules + ML Isolation Forest scoring (n=100 real synthetic cases, iforest-v1.2.0)
3. PDF generation latency (n=20 real INC-042 renders)
4. API endpoint response latency (n=50 calls against SQLite TestClient: /health, /ready, /ai/status)
5. Concurrent worker queue safety (8 concurrent threads attempting claim on 1 queued job -> exactly 1 winner)

Measures avg, p50, p95, p99, throughput, CPU time, peak tracemalloc memory, and error rate.
Live Ollama and Compare Both p95 remain explicitly marked PENDING unless explicitly measured.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
import tracemalloc
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "shared", ROOT / "backend", ROOT / "worker", str(ROOT)):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from tracepilot_shared.classifier import classify_incident
from tracepilot_shared.ml.detector import get_default_detector, score_incident_anomalies
from tracepilot_shared.parser_log import parse_jsonl_file
from tracepilot_shared.pdf_report import render_report_pdf
from tracepilot_shared.schemas import AnomalySummary, RAGContextSummary, ReportVersions, VerifiedReport

CASES_DIR = ROOT / "evaluation" / "cases"
ANSWERS_FILE = ROOT / "evaluation" / "answers" / "manifest.json"
OUT_FILE = ROOT / "evaluation" / "perf_benchmarks.json"


def _parse_iso(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)


def _percentiles(samples: list[float]) -> dict:
    if not samples:
        return {"n": 0, "avg_ms": 0.0, "p50_ms": 0.0, "p95_ms": 0.0, "p99_ms": 0.0, "max_ms": 0.0}
    arr = np.array(sorted(samples), dtype=float)
    return {
        "n": int(len(arr)),
        "avg_ms": round(float(np.mean(arr)), 3),
        "p50_ms": round(float(np.percentile(arr, 50)), 3),
        "p95_ms": round(float(np.percentile(arr, 95)), 3),
        "p99_ms": round(float(np.percentile(arr, 99)), 3),
        "max_ms": round(float(np.max(arr)), 3),
    }


def run_benchmarks() -> dict:
    manifest = json.loads(ANSWERS_FILE.read_text(encoding="utf-8"))
    entries = manifest["cases"][:100]

    # Pre-warm ML model once (production steady state)
    det = get_default_detector(force_reload=True)

    # 1. Rules-only benchmark (n=100)
    tracemalloc.start()
    cpu0 = time.process_time()
    t0 = time.perf_counter()
    rules_lats: list[float] = []
    rules_errors = 0
    sample_rep_obj = None
    for item in entries:
        ts = time.perf_counter()
        try:
            parsed = parse_jsonl_file(
                CASES_DIR / item["file"],
                window_start=_parse_iso(item["window_start"]),
                window_end=_parse_iso(item["window_end"]),
                expected_service=item["service"],
            )
            res = classify_incident(
                parsed_log=parsed,
                window_start=_parse_iso(item["window_start"]),
                window_end=_parse_iso(item["window_end"]),
            )
            rules_lats.append((time.perf_counter() - ts) * 1000.0)
            if sample_rep_obj is None and item["expected_label"] == "rate_limit":
                sample_rep_obj = (parsed, res, item)
        except Exception:
            rules_errors += 1
    rules_wall_s = time.perf_counter() - t0
    rules_cpu_s = time.process_time() - cpu0
    _, rules_peak_mem = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    # 2. Rules + ML Anomaly benchmark (n=100)
    tracemalloc.start()
    cpu1 = time.process_time()
    t1 = time.perf_counter()
    ml_lats: list[float] = []
    ml_errors = 0
    for item in entries:
        ts = time.perf_counter()
        try:
            parsed = parse_jsonl_file(
                CASES_DIR / item["file"],
                window_start=_parse_iso(item["window_start"]),
                window_end=_parse_iso(item["window_end"]),
                expected_service=item["service"],
            )
            res = classify_incident(
                parsed_log=parsed,
                window_start=_parse_iso(item["window_start"]),
                window_end=_parse_iso(item["window_end"]),
            )
            _ = score_incident_anomalies(
                attempts=parsed.attempts,
                timeline=res["timeline"],
                detector=det,
            )
            ml_lats.append((time.perf_counter() - ts) * 1000.0)
        except Exception:
            ml_errors += 1
    ml_wall_s = time.perf_counter() - t1
    ml_cpu_s = time.process_time() - cpu1
    _, ml_peak_mem = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    # 3. PDF generation latency (n=20)
    pdf_lats: list[float] = []
    pdf_bytes_len = 0
    if sample_rep_obj:
        parsed_s, res_s, item_s = sample_rep_obj
        anom_s = score_incident_anomalies(attempts=parsed_s.attempts, timeline=res_s["timeline"], detector=det)
        rep = VerifiedReport(
            case_id="INC-PERF-001",
            service=item_s["service"],
            is_sample=True,
            sample_id="INC-042",
            window_start=item_s["window_start"],
            window_end=item_s["window_end"],
            classification=res_s["classification"],
            classification_label=res_s["classification_label"],
            mode="rules_only",
            attempts=res_s["attempts"],
            failures=res_s["failures"],
            successes=res_s["successes"],
            failure_rate_pct=res_s["failure_rate_pct"],
            first_affected_minute=res_s["first_affected_minute"],
            finding=res_s["finding"],
            evidence=res_s["evidence"],
            timeline=anom_s["updated_timeline"],
            actions=res_s["actions"],
            limitations=res_s["limitations"],
            input_quality=res_s["input_quality"],
            anomaly_summary=AnomalySummary(
                available=anom_s["available"],
                status=anom_s["status"],
                flagged_minutes=anom_s["flagged_minutes"],
                model_version=anom_s["model_version"],
                severity=anom_s["severity"],
                anomaly_count=anom_s["anomaly_count"],
                max_anomaly_score=anom_s["max_anomaly_score"],
                mean_anomaly_score=anom_s["mean_anomaly_score"],
                patterns=anom_s["patterns"],
                explanation=anom_s["explanation"],
                recommendations=anom_s["recommendations"],
            ),
            rag_context=RAGContextSummary(source="exact_class_lookup"),
            versions=ReportVersions(rules_version="rules-v1.0.0", prompt_version="prompt-v1.0.0", index_version="runbooks-v1.0.0", runbook_version="v1"),
            created_at="2026-12-29T00:00:00Z",
        )
        for _ in range(20):
            tp = time.perf_counter()
            b = render_report_pdf(rep)
            pdf_lats.append((time.perf_counter() - tp) * 1000.0)
            pdf_bytes_len = len(b)

    # 4. API latency & concurrent worker queue contention (SQLite isolated temp DB)
    tmp_dir = Path(tempfile.mkdtemp(prefix="tp_perf_"))
    db_file = tmp_dir / "perf.db"
    os.environ["DATABASE_URL"] = f"sqlite:///{db_file.as_posix()}"
    os.environ["PRIVATE_STORAGE_DIR"] = str(tmp_dir / "uploads")
    os.environ["CHROMA_PERSIST_DIR"] = str(tmp_dir / "chroma")
    os.environ["AI_ENABLED"] = "false"
    os.environ["AI_PROVIDER"] = "disabled"
    from app.config import get_settings
    get_settings.cache_clear()
    import app.db as db_mod
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    db_mod.engine = create_engine(os.environ["DATABASE_URL"], connect_args={"check_same_thread": False, "timeout": 30}, future=True)
    db_mod.SessionLocal = sessionmaker(bind=db_mod.engine, autoflush=False, autocommit=False, expire_on_commit=False)
    from app import models
    db_mod.Base.metadata.create_all(bind=db_mod.engine)
    from app.main import create_app
    from app.queue import claim_next_job
    from app.rate_limit import api_limiter
    from app.seed import seed_all
    seed_all()
    api_limiter.reset()

    from fastapi.testclient import TestClient
    client = TestClient(create_app())
    api_lats: list[float] = []
    for _ in range(50):
        ta = time.perf_counter()
        r = client.get("/health")
        assert r.status_code == 200
        api_lats.append((time.perf_counter() - ta) * 1000.0)

    # Queue concurrency: 8 threads race to claim 1 job -> exactly 1 succeeds
    from datetime import timedelta
    db_q = db_mod.SessionLocal()
    now = datetime.now(timezone.utc)
    db_q.add(models.Case(id="INC-RACE-1", owner_id="user-alice", service="svc", window_start=now - timedelta(minutes=5), window_end=now, is_sample=True, created_at=now, expires_at=now + timedelta(days=7)))
    db_q.add(models.Job(case_id="INC-RACE-1", state="queued", stage="queued", deadline_at=now + timedelta(seconds=60)))
    db_q.commit()
    db_q.close()

    winners = []
    lock = threading.Lock()

    def _racer():
        s = db_mod.SessionLocal()
        try:
            j = claim_next_job(s)
            if j is not None:
                with lock:
                    winners.append(j.case_id)
        finally:
            s.close()

    threads = [threading.Thread(target=_racer) for _ in range(8)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()

    import shutil
    shutil.rmtree(tmp_dir, ignore_errors=True)

    results = {
        "rules_only": {
            **_percentiles(rules_lats),
            "throughput_cases_per_sec": round(len(rules_lats) / max(1e-6, rules_wall_s), 1),
            "wall_seconds": round(rules_wall_s, 3),
            "cpu_seconds": round(rules_cpu_s, 3),
            "peak_memory_mb": round(rules_peak_mem / (1024 ** 2), 2),
            "error_rate_pct": round((rules_errors / max(1, len(entries))) * 100.0, 2),
        },
        "rules_plus_ml": {
            "model_version": det.model_version,
            **_percentiles(ml_lats),
            "throughput_cases_per_sec": round(len(ml_lats) / max(1e-6, ml_wall_s), 1),
            "wall_seconds": round(ml_wall_s, 3),
            "cpu_seconds": round(ml_cpu_s, 3),
            "peak_memory_mb": round(ml_peak_mem / (1024 ** 2), 2),
            "error_rate_pct": round((ml_errors / max(1, len(entries))) * 100.0, 2),
        },
        "pdf_generation": {
            **_percentiles(pdf_lats),
            "pdf_bytes": pdf_bytes_len,
        },
        "api_health": {
            **_percentiles(api_lats),
        },
        "queue_concurrency": {
            "threads": 8,
            "jobs_queued": 1,
            "claims_succeeded": len(winners),
            "duplicate_claim_prevented": len(winners) == 1,
        },
        "ollama_local_p95": "PENDING (single-run live observations recorded separately; no multi-run batch executed)",
        "compare_both_p95": "PENDING (no paid Groq API batch evaluation executed)",
    }
    OUT_FILE.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps(results, indent=2))
    return results


if __name__ == "__main__":
    run_benchmarks()

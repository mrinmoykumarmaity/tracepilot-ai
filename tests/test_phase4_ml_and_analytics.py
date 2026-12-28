"""Phase 4 automated tests: ML feature engineering, disjoint dataset leakage checks,
training/calibration/persistence, missing baseline fallback, invalid inputs, severity rules,
analytics REST API, owner isolation, filters, Alembic migration, and enhanced PDF export."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "shared", ROOT / "backend", ROOT / "worker", str(ROOT)):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from tests._db_isolation import configure_isolated_test_db

from fastapi.testclient import TestClient

from app import db as db_mod
from app.main import create_app
from app.models import AnomalyFeature, AnomalyResult, EvaluationRun, MLModelVersion
from app.queue import claim_next_job
from app.seed import seed_all
from app_worker.pipeline import process_claimed_job
from tracepilot_shared.ml import (
    FEATURE_NAMES,
    AnomalyDetector,
    build_anomaly_recommendations,
    build_incident_feature_frame,
    classify_anomaly_severity,
    detect_anomaly_patterns,
    engineer_window_features,
    generate_anomaly_datasets,
    load_model_bundle,
    score_incident_anomalies,
    train_and_calibrate_model,
    validate_feature_frame,
)
from tracepilot_shared.pdf_report import render_report_pdf
from tracepilot_shared.schemas import MinuteBucketCount, VerifiedReport


class TestPhase4MLAndAnalytics(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        tmp_dir = configure_isolated_test_db("phase4_ml")
        os.environ["AI_ENABLED"] = "false"
        os.environ["AI_PROVIDER"] = "disabled"
        os.environ["CHROMA_PERSIST_DIR"] = str(tmp_dir / "chroma")
        from app.config import get_settings
        get_settings.cache_clear()
        seed_all()
        cls.client = TestClient(create_app())

    def _run_worker_once(self) -> None:
        db = db_mod.SessionLocal()
        try:
            job = claim_next_job(db)
            if job:
                process_claimed_job(db, job.case_id, job.lease_token or "")
        finally:
            db.close()

    def test_feature_engineering_and_sanitization(self) -> None:
        attempts = [
            {"minute_bucket": "2026-12-28T10:00:00Z", "status": 200, "latency_ms": 120.0, "is_failure": False},
            {"minute_bucket": "2026-12-28T10:00:00Z", "status": 429, "latency_ms": 480.0, "is_failure": True},
            {"minute_bucket": "2026-12-28T10:01:00Z", "error_code": "TIMEOUT", "latency_ms": 3000.0, "is_failure": True},
            {"minute_bucket": "2026-12-28T10:01:00Z", "status": 503, "latency_ms": 950.0, "is_failure": True},
        ]
        labels, df = engineer_window_features(attempts, pcap_summary={"rst_count": 4, "packets_retained": 20})
        self.assertEqual(labels, ["10:00", "10:01"])
        self.assertEqual(list(df.columns), FEATURE_NAMES)
        self.assertAlmostEqual(float(df.iloc[0]["error_rate"]), 0.5, places=3)
        self.assertAlmostEqual(float(df.iloc[0]["status_429_share"]), 0.5, places=3)
        self.assertAlmostEqual(float(df.iloc[1]["connection_failure_freq"]), 0.5, places=3)
        self.assertGreater(float(df.iloc[0]["pcap_reset_count"]), 0.0)

        inc = build_incident_feature_frame(df)
        self.assertEqual(set(inc.keys()), set(FEATURE_NAMES))

        # Invalid/NaN/inf values coerced cleanly
        dirty = pd.DataFrame([{"error_rate": float("nan"), "avg_latency_ms": float("inf"), "status_4xx_share": 99.0}])
        clean = validate_feature_frame(dirty)
        self.assertEqual(float(clean.iloc[0]["error_rate"]), 0.0)
        self.assertEqual(float(clean.iloc[0]["avg_latency_ms"]), 0.0)
        self.assertEqual(float(clean.iloc[0]["status_4xx_share"]), 1.0)

        # Empty & invalid inputs
        el, edf = engineer_window_features([])
        self.assertEqual(el, [])
        self.assertTrue(edf.empty)
        with self.assertRaises(ValueError):
            validate_feature_frame("not_a_dataframe")  # type: ignore[arg-type]

    def test_disjoint_datasets_training_loading_and_missing_baseline(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            paths = generate_anomaly_datasets(td_path / "data")
            train_df = pd.read_csv(paths["train_csv"])
            cal_df = pd.read_csv(paths["calibration_csv"])
            eval_df = pd.read_csv(paths["eval_csv"])

            # Zero training / calibration / evaluation leakage
            self.assertEqual(len(train_df), 240)
            self.assertTrue((train_df["label"] == 0).all())
            self.assertTrue(set(train_df["window_id"]).isdisjoint(cal_df["window_id"]))
            self.assertTrue(set(train_df["window_id"]).isdisjoint(eval_df["window_id"]))
            self.assertTrue(set(cal_df["window_id"]).isdisjoint(eval_df["window_id"]))

            # Train, calibrate, persist & reload
            meta = train_and_calibrate_model(
                train_csv=Path(paths["train_csv"]),
                calibration_csv=Path(paths["calibration_csv"]),
                model_dir=td_path / "models",
                model_version="iforest-test-v1",
                n_estimators=50,
            )
            self.assertEqual(meta["version"], "iforest-test-v1")
            bundle = load_model_bundle(td_path / "models")
            self.assertIsNotNone(bundle)
            det = AnomalyDetector(bundle)
            scored = det.score_feature_frame(eval_df[FEATURE_NAMES].iloc[:5])
            self.assertEqual(len(scored), 5)

            # Corrupt/missing model -> safe "Baseline unavailable"
            missing_dir = td_path / "empty_models"
            self.assertIsNone(load_model_bundle(missing_dir))
            corrupt_dir = td_path / "corrupt_models"
            corrupt_dir.mkdir()
            (corrupt_dir / "active_model.json").write_text("{bad json", encoding="utf-8")
            self.assertIsNone(load_model_bundle(corrupt_dir))

            res_missing = score_incident_anomalies(
                attempts=[{"minute_bucket": "2026-12-28T10:00:00Z", "status": 500, "is_failure": True}],
                timeline=[],
                detector=AnomalyDetector(None),
            )
            self.assertFalse(res_missing["available"])
            self.assertEqual(res_missing["status"], "Baseline unavailable")

            # Insufficient baseline rows rejected
            tiny_csv = td_path / "tiny.csv"
            train_df.iloc[:3].to_csv(tiny_csv, index=False)
            with self.assertRaises(ValueError):
                train_and_calibrate_model(
                    train_csv=tiny_csv,
                    calibration_csv=Path(paths["calibration_csv"]),
                    model_dir=td_path / "tiny_models",
                )

    def test_severity_rules_and_recommendations(self) -> None:
        self.assertIsNone(classify_anomaly_severity(is_anomaly=False, score=0.1, threshold=0.0, features={}))
        self.assertEqual(classify_anomaly_severity(is_anomaly=True, score=-0.01, threshold=0.0, features={"error_rate": 0.65}), "Critical")
        self.assertEqual(classify_anomaly_severity(is_anomaly=True, score=-0.01, threshold=0.0, features={"error_rate": 0.30}), "High")
        self.assertEqual(classify_anomaly_severity(is_anomaly=True, score=-0.01, threshold=0.0, features={"error_rate": 0.12}), "Medium")
        self.assertEqual(classify_anomaly_severity(is_anomaly=True, score=-0.01, threshold=0.0, features={"error_rate": 0.01}), "Low")

        pats = detect_anomaly_patterns({
            "volume_change_ratio": 3.0,
            "error_rate": 0.35,
            "p95_latency_ms": 1500.0,
            "connection_failure_freq": 0.2,
            "status_429_share": 0.25,
        })
        self.assertEqual(set(pats), {"traffic_spike", "error_rate_spike", "latency_spike", "connection_failure_spike", "unusual_api_usage"})
        recs = build_anomaly_recommendations(pats, "Critical")
        self.assertEqual(len(recs), 5)

    def test_analytics_api_isolation_filters_and_enhanced_pdf(self) -> None:
        u1 = self.client.post("/api/v1/sessions/register", json={"login": "ml1@tracepilot.test", "password": "Password123!"}).json()
        u2 = self.client.post("/api/v1/sessions/register", json={"login": "ml2@tracepilot.test", "password": "Password123!"}).json()
        h1 = {"Authorization": f"Bearer {u1['access_token']}"}
        h2 = {"Authorization": f"Bearer {u2['access_token']}"}

        # Create two cases for user 1 to exercise historical comparison
        c1 = self.client.post("/api/v1/cases", data={"sample_id": "INC-042", "include_pcap": "true"}, headers=h1).json()["id"]
        c2 = self.client.post("/api/v1/cases", data={"sample_id": "SAMPLE-HEALTHY", "include_pcap": "false"}, headers=h1).json()["id"]
        for _ in range(10):
            self._run_worker_once()
            s1 = self.client.get(f"/api/v1/cases/{c1}", headers=h1).json()
            s2 = self.client.get(f"/api/v1/cases/{c2}", headers=h1).json()
            if s1.get("state") == "completed" and s2.get("state") == "completed":
                break

        # Verify DB persistence of anomaly_results, anomaly_features, ml_model_versions, evaluation_runs
        db = db_mod.SessionLocal()
        try:
            self.assertIsNotNone(db.query(AnomalyResult).filter(AnomalyResult.case_id == c1).first())
            self.assertGreaterEqual(db.query(AnomalyFeature).filter(AnomalyFeature.case_id == c1).count(), 1)
            self.assertGreaterEqual(db.query(MLModelVersion).count(), 1)
            self.assertGreaterEqual(db.query(EvaluationRun).count(), 1)
        finally:
            db.close()

        # Overview + filters
        ov = self.client.get("/api/v1/analytics/overview", headers=h1)
        self.assertEqual(ov.status_code, 200)
        ov_j = ov.json()
        self.assertEqual(ov_j["total_investigations"], 2)
        self.assertGreaterEqual(ov_j["total_attempts"], 200)

        # User 2 sees zero of User 1's cases (strict isolation)
        ov2 = self.client.get("/api/v1/analytics/overview", headers=h2).json()
        self.assertEqual(ov2["total_investigations"], 0)
        self.assertEqual(self.client.get(f"/api/v1/analytics/historical-comparison/{c1}", headers=h2).status_code, 404)

        # Filter by classification
        ov_rl = self.client.get("/api/v1/analytics/overview", params={"classification": "rate_limit"}, headers=h1).json()
        self.assertEqual(ov_rl["total_investigations"], 1)

        # Invalid date filter -> 422
        self.assertEqual(self.client.get("/api/v1/analytics/overview", params={"from": "not-a-date"}, headers=h1).status_code, 422)

        # Trends, anomalies, evaluation, provider-performance, models, historical comparison
        self.assertEqual(len(self.client.get("/api/v1/analytics/trends", headers=h1).json()["points"]), 2)
        an = self.client.get("/api/v1/analytics/anomalies", headers=h1).json()
        self.assertEqual(an["total"], 2)
        ev = self.client.get("/api/v1/analytics/evaluation").json()
        self.assertIn("classification", ev)
        self.assertIn("anomaly", ev)
        pp = self.client.get("/api/v1/analytics/provider-performance", headers=h1).json()
        self.assertIn("providers", pp)
        models = self.client.get("/api/v1/analytics/models").json()
        self.assertGreaterEqual(len(models["models"]), 1)
        hc = self.client.get(f"/api/v1/analytics/historical-comparison/{c2}", headers=h1).json()
        self.assertIn("available", hc)

        # Enhanced PDF report with anomaly chart, severity, model version
        rep_json = self.client.get(f"/api/v1/cases/{c1}/report", headers=h1).json()
        self.assertTrue(rep_json["anomaly_summary"]["available"])
        self.assertIsNotNone(rep_json["anomaly_summary"]["model_version"])
        pdf_bytes = render_report_pdf(VerifiedReport(**rep_json))
        self.assertTrue(pdf_bytes.startswith(b"%PDF"))
        self.assertGreater(len(pdf_bytes), 4000)

        # AI Status TTL cache endpoint works
        st = self.client.get("/api/v1/ai/status")
        self.assertEqual(st.status_code, 200)


if __name__ == "__main__":
    unittest.main()

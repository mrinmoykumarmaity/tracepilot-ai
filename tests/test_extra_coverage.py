"""Extra coverage tests for anomaly detection, runbook chunking/lookup, health endpoints, and private upload path."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "shared", ROOT / "backend", ROOT / "worker"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from tests._db_isolation import configure_isolated_test_db

from fastapi.testclient import TestClient

from tracepilot_shared.anomaly import detect_timeline_anomalies
from tracepilot_shared.schemas import MinuteBucketCount
from app import db as db_mod
from app.main import create_app
from app.seed import seed_all
from app_worker.rag import chunk_text_by_tokens, retrieve_runbook_sections


class TestExtraCoverage(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        configure_isolated_test_db("extra_cov")
        seed_all()
        cls.client = TestClient(create_app())

    def test_anomaly_baseline_unavailable_and_with_baseline(self) -> None:
        tl = [
            MinuteBucketCount(minute="2026-12-28T10:00:00Z", label="10:00", attempts=10, failures=0, successes=10, failure_rate_pct=0.0, median_latency_ms=100.0),
            MinuteBucketCount(minute="2026-12-28T10:01:00Z", label="10:01", attempts=200, failures=180, successes=20, failure_rate_pct=90.0, median_latency_ms=2500.0),
        ]
        _, summary_no_base = detect_timeline_anomalies(tl, baseline_windows=None)
        self.assertFalse(summary_no_base.available)
        self.assertEqual(summary_no_base.status, "Baseline unavailable")

        baseline = [(10, 0.0, 100.0 + i) for i in range(12)]
        updated, summary_base = detect_timeline_anomalies(tl, baseline_windows=baseline)
        self.assertTrue(summary_base.available)
        self.assertTrue(any(b.anomaly_flag for b in updated))

    def test_rag_chunker_and_exact_class_lookup(self) -> None:
        words = " ".join(f"w{i}" for i in range(500))
        chunks = chunk_text_by_tokens(words, max_tokens=350, overlap=50)
        self.assertGreaterEqual(len(chunks), 2)

        db = db_mod.SessionLocal()
        try:
            sections, src = retrieve_runbook_sections(db, "rate_limit", "HTTP 429 quota retry")
            self.assertIn(src, ("chroma", "exact_class_lookup"))
            self.assertGreaterEqual(len(sections), 1)
            self.assertEqual(sections[0]["guide_ref"], "R01:v1:s2")
            none_sec, none_src = retrieve_runbook_sections(db, "healthy", "ok")
            self.assertEqual(none_sec, [])
            self.assertEqual(none_src, "none_required")
        finally:
            db.close()

    def test_health_ready_samples_and_private_upload(self) -> None:
        self.assertEqual(self.client.get("/health").status_code, 200)
        self.assertEqual(self.client.get("/ready").status_code, 200)
        samples_resp = self.client.get("/api/v1/samples")
        self.assertEqual(samples_resp.status_code, 200)
        self.assertEqual(len(samples_resp.json()["samples"]), 3)

        # Login as Alice and test private upload + invalid PCAP-only rejection + list_cases
        login = self.client.post("/api/v1/sessions", json={"mode": "login", "login": "alice@tracepilot.demo", "password": "TracePilot!Alice2026"})
        tok = login.json()["access_token"]
        h = {"Authorization": f"Bearer {tok}"}

        no_log = self.client.post(
            "/api/v1/cases",
            data={"service": "s", "start": "2026-12-28T10:00:00Z", "end": "2026-12-28T10:05:00Z"},
            headers=h,
        )
        self.assertEqual(no_log.status_code, 422)

        log_content = (
            '{"ts":"2026-12-28T10:00:10Z","service":"demo-svc","attempt_id":"u-1","status":200}\n'
            '{"ts":"2026-12-28T10:00:20Z","service":"demo-svc","attempt_id":"u-2","status":401}\n'
        ).encode("utf-8")
        up = self.client.post(
            "/api/v1/cases",
            data={"service": "demo-svc", "start": "2026-12-28T10:00:00Z", "end": "2026-12-28T10:05:00Z"},
            files={"log_file": ("demo.jsonl", log_content, "application/json")},
            headers=h,
        )
        self.assertEqual(up.status_code, 202)
        listing = self.client.get("/api/v1/cases", headers=h)
        self.assertEqual(listing.status_code, 200)
        self.assertGreaterEqual(len(listing.json()["items"]), 1)

        # Bad archive disguised as log
        bad_zip = self.client.post(
            "/api/v1/cases",
            data={"service": "demo-svc", "start": "2026-12-28T10:00:00Z", "end": "2026-12-28T10:05:00Z"},
            files={"log_file": ("bad.jsonl", b"PK\x03\x04zipdata", "application/json")},
            headers=h,
        )
        self.assertEqual(bad_zip.status_code, 415)


if __name__ == "__main__":
    unittest.main()

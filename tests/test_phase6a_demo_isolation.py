"""Phase 6A automated tests for recruiter demo mode isolation and 7 synthetic sample scenarios."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "shared", ROOT / "backend", ROOT / "worker"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import get_settings
from app.db import Base, get_db
from app.main import app
from app.routes.samples import load_sample_manifest
from app.seed import seed_all
from tracepilot_shared.parser_log import parse_jsonl_file, parse_utc_timestamp


class TestPhase6ADemoIsolation(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "p6a_demo.db"
        self.chroma_dir = Path(self.tmp.name) / "chroma"
        self.engine = create_engine(f"sqlite:///{self.db_path}", connect_args={"check_same_thread": False}, future=True)
        Base.metadata.create_all(self.engine)
        self.SessionLocal = sessionmaker(bind=self.engine, future=True)

        self.env_patch = patch.dict(
            os.environ,
            {
                "DATABASE_URL": f"sqlite:///{self.db_path}",
                "PRIVATE_STORAGE_DIR": str(Path(self.tmp.name) / "uploads"),
                "CHROMA_PERSIST_DIR": str(self.chroma_dir),
                "GROQ_ENABLED": "false",
                "AI_ENABLED": "false",
            },
            clear=False,
        )
        self.env_patch.start()
        get_settings.cache_clear()

        def _override_db():
            db = self.SessionLocal()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = _override_db
        with self.SessionLocal() as db:
            seed_all(db)
        self.client = TestClient(app)

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        self.engine.dispose()
        self.env_patch.stop()
        get_settings.cache_clear()
        self.tmp.cleanup()

    def test_all_seven_synthetic_samples_valid(self) -> None:
        manifest = load_sample_manifest()
        ids = {m["sample_id"] for m in manifest}
        expected = {
            "INC-042",
            "SAMPLE-HEALTHY",
            "SAMPLE-AMBIGUOUS",
            "SAMPLE-SERVER-503",
            "SAMPLE-AUTH-401",
            "SAMPLE-DNS-NXDOMAIN",
            "SAMPLE-TIMEOUT",
        }
        self.assertTrue(expected.issubset(ids))
        samples_dir = ROOT / "samples" / "data"
        for entry in manifest:
            log_path = samples_dir / entry["log_file"]
            self.assertTrue(log_path.exists(), f"Missing {log_path}")
            parsed = parse_jsonl_file(
                log_path,
                parse_utc_timestamp(entry["window_start"]),
                parse_utc_timestamp(entry["window_end"]),
                expected_service=entry["service"],
            )
            self.assertGreater(parsed.quality.accepted_rows, 0)
            self.assertTrue(entry["synthetic"])

    def test_guest_demo_restrictions_and_isolation(self) -> None:
        # Guest demo session
        r_guest = self.client.post("/api/v1/sessions", json={"mode": "guest"})
        self.assertEqual(r_guest.status_code, 200)
        g_info = r_guest.json()
        self.assertTrue(g_info["sample_only"])
        g_headers = {"Authorization": f"Bearer {g_info['access_token']}"}

        # 1. Guest blocked from System Health admin metrics -> 403
        r_mon = self.client.get("/api/v1/monitoring/health", headers=g_headers)
        self.assertEqual(r_mon.status_code, 403)
        self.assertEqual(r_mon.json()["error_code"], "DEMO_ADMIN_RESTRICTED")

        # 2. Guest blocked from private file upload -> 403
        r_up = self.client.post(
            "/api/v1/cases",
            headers=g_headers,
            data={
                "service": "svc",
                "start": "2026-12-28T10:00:00Z",
                "end": "2026-12-28T10:05:00Z",
            },
            files={"log_file": ("priv.jsonl", b'{"ts":"2026-12-28T10:01:00Z","service":"svc","attempt_id":"1","status":500}\n', "application/jsonl")},
        )
        self.assertEqual(r_up.status_code, 403)
        self.assertEqual(r_up.json()["error_code"], "GUEST_SAMPLE_ONLY")

        # 3. Guest requesting Groq/Compare on sample is clamped server-side to disabled (rules_only)
        r_case = self.client.post(
            "/api/v1/cases",
            headers=g_headers,
            data={"sample_id": "SAMPLE-SERVER-503", "ai_provider": "compare"},
        )
        self.assertEqual(r_case.status_code, 202)
        cid = r_case.json()["id"]
        with self.SessionLocal() as db:
            from app.models import Job
            job = db.get(Job, cid)
            self.assertEqual((job.quality_json or {}).get("_requested_ai_provider"), "disabled")

        # 4. Cross-user isolation: Alice cannot see guest's case
        r_alice = self.client.post(
            "/api/v1/sessions",
            json={"mode": "login", "login": "alice@tracepilot.demo", "password": "TracePilot!Alice2026"},
        )
        self.assertEqual(r_alice.status_code, 200)
        a_headers = {"Authorization": f"Bearer {r_alice.json()['access_token']}"}
        self.assertEqual(self.client.get(f"/api/v1/cases/{cid}", headers=a_headers).status_code, 404)


if __name__ == "__main__":
    unittest.main()

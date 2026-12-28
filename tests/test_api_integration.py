"""End-to-end API integration tests: auth, owner isolation (404), idempotency (409), samples, worker pipeline, PDF export, and delete."""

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

from app import db as db_mod
from app.main import create_app
from app.queue import claim_next_job
from app.seed import seed_all
from app_worker.pipeline import process_claimed_job


class TestAPIIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        tmp_dir = configure_isolated_test_db("api_integration")
        os.environ["AI_ENABLED"] = "false"
        os.environ["AI_PROVIDER"] = "disabled"
        os.environ["CHROMA_PERSIST_DIR"] = str(tmp_dir / "chroma")
        from app.config import get_settings
        get_settings.cache_clear()
        seed_all()
        cls.client = TestClient(create_app())

    def _login(self, login: str, password: str) -> str:
        resp = self.client.post("/api/v1/sessions", json={"mode": "login", "login": login, "password": password})
        self.assertEqual(resp.status_code, 200)
        return resp.json()["access_token"]

    def _run_worker_once(self) -> None:
        db = db_mod.SessionLocal()
        try:
            job = claim_next_job(db)
            if job:
                process_claimed_job(db, job.case_id, job.lease_token or "")
        finally:
            db.close()

    def test_full_inc_042_owner_isolation_idempotency_pdf_delete(self) -> None:
        alice_tok = self._login("alice@tracepilot.demo", "TracePilot!Alice2026")
        bob_tok = self._login("bob@tracepilot.demo", "TracePilot!Bob2026")

        # Create INC-042 with Idempotency-Key
        h_alice = {"Authorization": f"Bearer {alice_tok}", "Idempotency-Key": "idem-inc-042"}
        r1 = self.client.post("/api/v1/cases", data={"sample_id": "INC-042", "include_pcap": "true"}, headers=h_alice)
        self.assertEqual(r1.status_code, 202)
        case_id = r1.json()["id"]

        # Replay same payload + same key -> returns same case ID
        r_replay = self.client.post("/api/v1/cases", data={"sample_id": "INC-042", "include_pcap": "true"}, headers=h_alice)
        self.assertEqual(r_replay.status_code, 202)
        self.assertEqual(r_replay.json()["id"], case_id)

        # Conflicting payload under same key -> 409
        r_conflict = self.client.post("/api/v1/cases", data={"sample_id": "SAMPLE-HEALTHY"}, headers=h_alice)
        self.assertEqual(r_conflict.status_code, 409)

        # Process job through real worker pipeline
        self._run_worker_once()

        # Alice reads status & report
        s = self.client.get(f"/api/v1/cases/{case_id}", headers={"Authorization": f"Bearer {alice_tok}"})
        self.assertEqual(s.status_code, 200)
        self.assertEqual(s.json()["state"], "completed")

        rep = self.client.get(f"/api/v1/cases/{case_id}/report", headers={"Authorization": f"Bearer {alice_tok}"})
        self.assertEqual(rep.status_code, 200)
        body = rep.json()
        self.assertEqual(body["attempts"], 200)
        self.assertEqual(body["failures"], 150)
        self.assertEqual(body["successes"], 50)
        self.assertEqual(body["classification"], "rate_limit")
        self.assertEqual(body["mode"], "rules_only")

        # PDF content negotiation
        pdf_resp = self.client.get(
            f"/api/v1/cases/{case_id}/report",
            headers={"Authorization": f"Bearer {alice_tok}", "Accept": "application/pdf"},
        )
        self.assertEqual(pdf_resp.status_code, 200)
        self.assertEqual(pdf_resp.headers["content-type"], "application/pdf")
        self.assertTrue(pdf_resp.content.startswith(b"%PDF"))

        # Evidence filter for minute 10:01
        ev_1001 = self.client.get(
            f"/api/v1/cases/{case_id}/evidence",
            params={"kind": "attempt_row", "from": "2026-12-28T10:01:00Z", "to": "2026-12-28T10:02:00Z"},
            headers={"Authorization": f"Bearer {alice_tok}"},
        )
        self.assertEqual(ev_1001.status_code, 200)
        rows_1001 = ev_1001.json()["items"]
        self.assertEqual(len(rows_1001), 40)
        fails_1001 = sum(1 for r in rows_1001 if r["safe_facts"]["is_failure"])
        self.assertEqual(fails_1001, 36)

        # Cross-owner isolation: Bob gets 404 on EVERY route
        h_bob = {"Authorization": f"Bearer {bob_tok}"}
        self.assertEqual(self.client.get(f"/api/v1/cases/{case_id}", headers=h_bob).status_code, 404)
        self.assertEqual(self.client.get(f"/api/v1/cases/{case_id}/report", headers=h_bob).status_code, 404)
        self.assertEqual(self.client.get(f"/api/v1/cases/{case_id}/report", headers={**h_bob, "Accept": "application/pdf"}).status_code, 404)
        self.assertEqual(self.client.get(f"/api/v1/cases/{case_id}/evidence", headers=h_bob).status_code, 404)
        self.assertEqual(self.client.post(f"/api/v1/cases/{case_id}/questions", json={"question": "why?"}, headers=h_bob).status_code, 404)
        self.assertEqual(self.client.delete(f"/api/v1/cases/{case_id}", headers=h_bob).status_code, 404)

        # Alice deletes => immediate 404
        d = self.client.delete(f"/api/v1/cases/{case_id}", headers={"Authorization": f"Bearer {alice_tok}"})
        self.assertEqual(d.status_code, 202)
        self.assertEqual(self.client.get(f"/api/v1/cases/{case_id}", headers={"Authorization": f"Bearer {alice_tok}"}).status_code, 404)

    def test_guest_restricted_to_samples(self) -> None:
        g = self.client.post("/api/v1/sessions", json={"mode": "guest"})
        self.assertEqual(g.status_code, 200)
        tok = g.json()["access_token"]
        h = {"Authorization": f"Bearer {tok}"}

        # Private upload blocked for guest
        up = self.client.post(
            "/api/v1/cases",
            data={"service": "s", "start": "2026-12-28T10:00:00Z", "end": "2026-12-28T10:05:00Z"},
            files={"log_file": ("a.jsonl", b'{"ts":"2026-12-28T10:00:00Z","service":"s","attempt_id":"1","status":200}\n', "application/json")},
            headers=h,
        )
        self.assertEqual(up.status_code, 403)

    def test_owner_queue_limit_max_2(self) -> None:
        bob_tok = self._login("bob@tracepilot.demo", "TracePilot!Bob2026")
        h = {"Authorization": f"Bearer {bob_tok}"}
        r1 = self.client.post("/api/v1/cases", data={"sample_id": "SAMPLE-HEALTHY"}, headers=h)
        r2 = self.client.post("/api/v1/cases", data={"sample_id": "SAMPLE-AMBIGUOUS"}, headers=h)
        r3 = self.client.post("/api/v1/cases", data={"sample_id": "INC-042"}, headers=h)
        self.assertEqual(r1.status_code, 202)
        self.assertEqual(r2.status_code, 202)
        self.assertEqual(r3.status_code, 429)


if __name__ == "__main__":
    unittest.main()

"""Tests for transactional lease claiming, retry boundary, deletion race, and clock-controlled retention."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "shared", ROOT / "backend", ROOT / "worker"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from tests._db_isolation import configure_isolated_test_db
from app import db as db_mod
from app.models import Case, Job, Report, Upload, User
from app.queue import claim_next_job, publish_report_atomic, renew_lease
from app.storage import run_retention_sweep, store_private_bytes


class TestQueueAndRetention(unittest.TestCase):
    def setUp(self) -> None:
        configure_isolated_test_db("queue_ret")
        self.db = db_mod.SessionLocal()
        self.now = datetime(2026, 12, 28, 10, 0, 0, tzinfo=timezone.utc)
        self.db.add(User(id="u-q", login="q@test.local", password_hash="x", role="user"))
        self.db.commit()

    def tearDown(self) -> None:
        self.db.close()

    def test_lease_expiry_retry_once_and_deadline(self) -> None:
        cid = "INC-LEASE-1"
        self.db.add(Case(
            id=cid,
            owner_id="u-q",
            service="svc",
            window_start=self.now,
            window_end=self.now + timedelta(minutes=5),
            created_at=self.now,
            expires_at=self.now + timedelta(days=7),
        ))
        self.db.add(Job(
            case_id=cid,
            state="queued",
            stage="queued",
            tries=0,
            deadline_at=self.now + timedelta(seconds=60),
            created_at=self.now,
            updated_at=self.now,
        ))
        self.db.commit()

        j1 = claim_next_job(self.db, now=self.now)
        self.assertIsNotNone(j1)
        self.assertEqual(j1.tries, 1)
        tok1 = j1.lease_token

        # Before expiry, cannot reclaim
        self.assertIsNone(claim_next_job(self.db, now=self.now + timedelta(seconds=5)))

        # Renew extends lease
        self.assertTrue(renew_lease(self.db, cid, tok1, now=self.now + timedelta(seconds=5)))

        # After lease expiry (25s), worker 2 can reclaim (retry #1 -> tries=2)
        j2 = claim_next_job(self.db, now=self.now + timedelta(seconds=25))
        self.assertIsNotNone(j2)
        self.assertEqual(j2.tries, 2)
        self.assertNotEqual(j2.lease_token, tok1)

        # Old lease holder cannot publish
        ok_stale = publish_report_atomic(
            self.db, cid, tok1, {"case_id": cid}, "healthy", "rules_only", {}, {}, [], [], {}, now=self.now + timedelta(seconds=26)
        )
        self.assertFalse(ok_stale)

        # If second lease expires too (45s), exhausted => marked failed
        self.assertIsNone(claim_next_job(self.db, now=self.now + timedelta(seconds=45)))
        self.db.expire_all()
        final_job = self.db.get(Job, cid)
        self.assertEqual(final_job.state, "failed")
        self.assertEqual(final_job.error_code, "LEASE_RETRY_EXHAUSTED")

    def test_deletion_blocks_late_worker_publish(self) -> None:
        cid = "INC-DEL-RACE"
        self.db.add(Case(
            id=cid,
            owner_id="u-q",
            service="svc",
            window_start=self.now,
            window_end=self.now + timedelta(minutes=5),
            created_at=self.now,
            expires_at=self.now + timedelta(days=7),
        ))
        self.db.add(Job(
            case_id=cid,
            state="queued",
            stage="queued",
            tries=0,
            deadline_at=self.now + timedelta(seconds=60),
            created_at=self.now,
            updated_at=self.now,
        ))
        self.db.commit()

        claimed = claim_next_job(self.db, now=self.now)
        self.assertIsNotNone(claimed)

        # Owner deletes case mid-flight
        c = self.db.get(Case, cid)
        c.deleted_at = self.now + timedelta(seconds=2)
        c.purge_after = self.now + timedelta(minutes=15)
        self.db.commit()

        # Late worker tries to publish => MUST fail and leave zero report
        ok = publish_report_atomic(
            self.db, cid, claimed.lease_token, {"case_id": cid}, "healthy", "rules_only", {}, {}, [], [], {}, now=self.now + timedelta(seconds=3)
        )
        self.assertFalse(ok)
        self.assertIsNone(self.db.get(Report, cid))

    def test_clock_controlled_retention_and_purge(self) -> None:
        cid = "INC-RET-1"
        obj_key, digest = store_private_bytes(b'{"ts":"2026-12-28T10:00:00Z"}\n', "jsonl")
        self.db.add(Case(
            id=cid,
            owner_id="u-q",
            service="svc",
            window_start=self.now,
            window_end=self.now + timedelta(minutes=5),
            created_at=self.now,
            expires_at=self.now + timedelta(days=7),
        ))
        self.db.add(Upload(
            id="up-ret-1",
            case_id=cid,
            kind="log",
            object_key=obj_key,
            original_name="raw.jsonl",
            bytes=30,
            sha256=digest,
            created_at=self.now,
            expires_at=self.now + timedelta(hours=24),
        ))
        self.db.commit()

        # Advance 25 hours -> raw upload removed, derived case remains
        s1 = run_retention_sweep(self.db, now=self.now + timedelta(hours=25))
        self.assertEqual(s1["raw_uploads_removed"], 1)
        self.assertIsNotNone(self.db.get(Case, cid))

        # Advance 8 days -> case expired & marked deleted
        s2 = run_retention_sweep(self.db, now=self.now + timedelta(days=8))
        self.assertGreaterEqual(s2["cases_expired"], 1)

        # Advance 8 days + 20 minutes -> case hard-purged
        s3 = run_retention_sweep(self.db, now=self.now + timedelta(days=8, minutes=20))
        self.assertGreaterEqual(s3["cases_purged"], 1)
        self.assertIsNone(self.db.get(Case, cid))


if __name__ == "__main__":
    unittest.main()

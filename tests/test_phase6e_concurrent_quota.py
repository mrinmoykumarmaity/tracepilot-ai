"""Phase 6E concurrency tests proving simultaneous requests cannot bypass demo AI quotas (mocked providers only)."""

from __future__ import annotations

import os
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "shared", ROOT / "backend", ROOT / "worker"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import get_settings
from app.db import Base
from app.demo_quota import get_demo_quota_status, reserve_demo_ai_quota, reset_inflight_for_tests
from app.models import Case, ProviderMetric, User


class TestConcurrentDemoQuota(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "conc_quota.db"
        self.engine = create_engine(
            f"sqlite:///{self.db_path}",
            connect_args={"check_same_thread": False},
            future=True,
        )
        Base.metadata.create_all(self.engine)
        self.SessionLocal = sessionmaker(bind=self.engine, future=True)
        self.env_patch = patch.dict(
            os.environ,
            {
                "DATABASE_URL": f"sqlite:///{self.db_path}",
                "UPLOAD_MODE": "sample_only",
                "AI_ENABLED": "true",
                "GROQ_ENABLED": "false",
                "DEMO_AI_MAX_CALLS_PER_GUEST": "3",
                "DEMO_AI_MAX_CALLS_GLOBAL_PER_DAY": "4",
            },
            clear=False,
        )
        self.env_patch.start()
        get_settings.cache_clear()
        reset_inflight_for_tests()

    def tearDown(self) -> None:
        reset_inflight_for_tests()
        self.engine.dispose()
        self.env_patch.stop()
        get_settings.cache_clear()
        self.tmp.cleanup()

    def test_twelve_concurrent_guest_requests_capped_strictly_at_three(self) -> None:
        barrier = threading.Barrier(12)
        results: list[tuple[str, str | None]] = []
        lock = threading.Lock()

        def _worker(idx: int) -> None:
            db = self.SessionLocal()
            try:
                barrier.wait(timeout=5.0)
                with reserve_demo_ai_quota(db, "guest-race", "groq") as (eff, fb):
                    if eff != "disabled":
                        # Simulate slow mocked upstream provider call holding the reservation
                        time.sleep(0.08)
                        now = datetime.now(timezone.utc)
                        if db.get(User, "guest-race") is None:
                            try:
                                db.add(User(id="guest-race", login="guest-race@demo.local", password_hash="x", role="guest"))
                                db.commit()
                            except Exception:
                                db.rollback()
                        cid = f"c-{idx}"
                        if db.get(Case, cid) is None:
                            db.add(Case(
                                id=cid, owner_id="guest-race", service="svc", is_sample=True,
                                window_start=now - timedelta(minutes=5), window_end=now, expires_at=now + timedelta(days=1),
                            ))
                        db.add(ProviderMetric(
                            id=f"pm-{idx}", case_id=cid, operation="chatbot", provider="groq",
                            model="mock", mode="assisted", verified=True, is_sample=True, created_at=now,
                        ))
                        db.commit()
                    with lock:
                        results.append((eff, fb))
            finally:
                db.close()

        with ThreadPoolExecutor(max_workers=12) as pool:
            list(pool.map(_worker, range(12)))

        allowed = [r for r in results if r[0] != "disabled"]
        blocked = [r for r in results if r[0] == "disabled"]
        self.assertEqual(len(allowed), 3, f"Expected strictly 3 allowed, got {results}")
        self.assertEqual(len(blocked), 9)
        self.assertTrue(all(r[1] == "demo_quota_exceeded_guest" for r in blocked))
        with self.SessionLocal() as db:
            st = get_demo_quota_status(db, "guest-race")
            self.assertEqual(st["guest_used"], 3)
            self.assertEqual(st["guest_remaining"], 0)

    def test_concurrent_global_limit_and_exception_release(self) -> None:
        barrier = threading.Barrier(8)
        results: list[tuple[str, str | None]] = []
        lock = threading.Lock()

        def _worker(i: int) -> None:
            owner = f"guest-{i}"
            db = self.SessionLocal()
            try:
                barrier.wait(timeout=5.0)
                with reserve_demo_ai_quota(db, owner, "auto") as (eff, fb):
                    if eff != "disabled":
                        time.sleep(0.05)
                    with lock:
                        results.append((eff, fb))
            finally:
                db.close()

        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(_worker, range(8)))

        # Global limit is 4 -> strictly 4 allowed, 4 blocked!
        self.assertEqual(sum(1 for r in results if r[0] != "disabled"), 4)
        self.assertEqual(sum(1 for r in results if r[1] == "demo_quota_exceeded_global"), 4)

    def test_exception_releases_reserved_sql_slot(self) -> None:
        # Exception inside reserved block MUST refund the SQL-backed slot cleanly
        with self.SessionLocal() as db:
            with self.assertRaises(RuntimeError):
                with reserve_demo_ai_quota(db, "exc-user", "compare") as (eff, _fb):
                    self.assertEqual(eff, "compare")
                    raise RuntimeError("mock provider crash")
            st = get_demo_quota_status(db, "exc-user")
            self.assertEqual(st["guest_used"], 0)
            self.assertEqual(st["global_used"], 0)


if __name__ == "__main__":
    unittest.main()

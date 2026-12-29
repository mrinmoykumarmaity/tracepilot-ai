"""Phase 7 multi-process test proving atomic SQL-backed AI quota enforcement across API & worker processes."""

from __future__ import annotations

import multiprocessing
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "shared", ROOT / "backend", ROOT / "worker"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import get_settings
from app.db import Base
from app.demo_quota import get_demo_quota_status, reserve_demo_ai_quota


def _proc_reserve(db_url: str, owner_id: str, barrier: multiprocessing.Barrier, out_q: multiprocessing.Queue) -> None:
    for p in (ROOT / "shared", ROOT / "backend", ROOT / "worker"):
        if str(p) not in sys.path:
            sys.path.insert(0, str(p))
    os.environ["DATABASE_URL"] = db_url
    os.environ["UPLOAD_MODE"] = "sample_only"
    os.environ["AI_ENABLED"] = "true"
    os.environ["GROQ_ENABLED"] = "false"
    os.environ["DEMO_AI_MAX_CALLS_PER_GUEST"] = "3"
    os.environ["DEMO_AI_MAX_CALLS_GLOBAL_PER_DAY"] = "3"
    from app.config import get_settings as _gs
    from app.demo_quota import reserve_demo_ai_quota as _res
    _gs.cache_clear()
    eng = create_engine(db_url, connect_args={"check_same_thread": False, "timeout": 15.0}, future=True)
    SL = sessionmaker(bind=eng, future=True)
    db = SL()
    try:
        barrier.wait(timeout=10.0)
        with _res(db, owner_id, "auto") as (eff, fb):
            out_q.put((eff, fb))
    finally:
        db.close()
        eng.dispose()


class TestCrossProcessDemoQuota(unittest.TestCase):
    def test_six_os_processes_strictly_capped_at_three(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "xproc.db"
            db_url = f"sqlite:///{db_path}"
            eng = create_engine(db_url, connect_args={"check_same_thread": False, "timeout": 15.0}, future=True)
            Base.metadata.create_all(eng)
            eng.dispose()

            barrier = multiprocessing.Barrier(6)
            out_q: multiprocessing.Queue = multiprocessing.Queue()
            procs = [
                multiprocessing.Process(target=_proc_reserve, args=(db_url, "shared-guest", barrier, out_q))
                for _ in range(6)
            ]
            for pr in procs:
                pr.start()
            for pr in procs:
                pr.join(timeout=20.0)
                self.assertEqual(pr.exitcode, 0)

            results = [out_q.get(timeout=5.0) for _ in range(6)]
            allowed = [r for r in results if r[0] != "disabled"]
            blocked = [r for r in results if r[0] == "disabled"]
            self.assertEqual(len(allowed), 3, f"Expected strictly 3 across OS processes, got {results}")
            self.assertEqual(len(blocked), 3)

            os.environ["DATABASE_URL"] = db_url
            os.environ["UPLOAD_MODE"] = "sample_only"
            os.environ["AI_ENABLED"] = "true"
            os.environ["DEMO_AI_MAX_CALLS_PER_GUEST"] = "3"
            os.environ["DEMO_AI_MAX_CALLS_GLOBAL_PER_DAY"] = "3"
            get_settings.cache_clear()
            eng2 = create_engine(db_url, connect_args={"check_same_thread": False}, future=True)
            with sessionmaker(bind=eng2, future=True)() as db:
                st = get_demo_quota_status(db, "shared-guest")
                self.assertEqual(st["guest_used"], 3)
                self.assertEqual(st["global_used"], 3)
            eng2.dispose()


if __name__ == "__main__":
    unittest.main()

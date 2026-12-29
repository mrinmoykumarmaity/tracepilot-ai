"""Phase 6D automated tests for SQL-backed demo AI quota enforcement and sample_only blocks."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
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
from app.demo_quota import apply_demo_quota, get_demo_quota_status
from app.main import app
from app.models import Case, ProviderMetric, User


class TestPhase6DDemoQuotaAndBlocks(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "p6d.db"
        self.engine = create_engine(f"sqlite:///{self.db_path}", connect_args={"check_same_thread": False}, future=True)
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
                "DEMO_AI_MAX_CALLS_GLOBAL_PER_DAY": "5",
            },
            clear=False,
        )
        self.env_patch.start()
        get_settings.cache_clear()

        def _override():
            db = self.SessionLocal()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = _override
        self.client = TestClient(app)

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        self.engine.dispose()
        self.env_patch.stop()
        get_settings.cache_clear()
        self.tmp.cleanup()

    def _seed_metric(self, db, owner_id: str, case_id: str, provider: str = "groq") -> None:
        now = datetime.now(timezone.utc)
        if db.get(User, owner_id) is None:
            db.add(User(id=owner_id, login=f"{owner_id}@demo.local", password_hash="x", role="guest"))
        if db.get(Case, case_id) is None:
            db.add(Case(
                id=case_id,
                owner_id=owner_id,
                service="support-bot",
                is_sample=True,
                window_start=now - timedelta(minutes=5),
                window_end=now,
                expires_at=now + timedelta(days=1),
            ))
        db.add(ProviderMetric(
            id=f"pm-{os.urandom(4).hex()}",
            case_id=case_id,
            operation="report",
            provider=provider,
            model="test-model",
            mode="assisted",
            verified=True,
            is_sample=True,
            created_at=now,
        ))
        db.commit()

    def test_guest_and_global_quotas_and_fallbacks(self) -> None:
        with self.SessionLocal() as db:
            # 0 used -> compare allowed
            self.assertEqual(apply_demo_quota(db, "g1", "compare"), ("compare", None))
            # Record 2 calls for g1 (1 remaining -> compare degrades to ollama)
            self._seed_metric(db, "g1", "c1", "groq")
            self._seed_metric(db, "g1", "c1", "ollama")
            self.assertEqual(apply_demo_quota(db, "g1", "compare"), ("ollama", "demo_quota_partial_compare_fallback_ollama"))
            # Record 1 more call (3/3 guest limit reached -> disabled rules_only fallback)
            self._seed_metric(db, "g1", "c1", "ollama")
            self.assertEqual(apply_demo_quota(db, "g1", "groq"), ("disabled", "demo_quota_exceeded_guest"))
            # Another guest g2 still has 2 remaining globally (3/5 global used)
            st2 = get_demo_quota_status(db, "g2")
            self.assertEqual(st2["guest_remaining"], 3)
            self.assertEqual(st2["global_remaining"], 2)
            # Exhaust global limit
            self._seed_metric(db, "g2", "c2", "groq")
            self._seed_metric(db, "g2", "c2", "ollama")
            self.assertEqual(apply_demo_quota(db, "g2", "auto"), ("disabled", "demo_quota_exceeded_global"))

    def test_sample_only_blocks_admin_and_registration(self) -> None:
        self.assertEqual(
            self.client.post("/api/v1/sessions/register", json={"login": "a@example.com", "password": "Password!1234"}).status_code,
            403,
        )
        self.assertEqual(
            self.client.post("/api/v1/sessions", json={"mode": "login", "login": "alice@tracepilot.demo", "password": "x"}).status_code,
            403,
        )
        self.assertEqual(self.client.post("/api/v1/ai/rag/reindex").status_code, 403)
        rg = self.client.post("/api/v1/sessions", json={"mode": "guest"})
        self.assertEqual(rg.status_code, 200)
        gh = {"Authorization": f"Bearer {rg.json()['access_token']}"}
        self.assertEqual(self.client.get("/api/v1/monitoring/health", headers=gh).status_code, 403)
        rq = self.client.get("/api/v1/ai/demo-quota", headers=gh)
        self.assertEqual(rq.status_code, 200)
        self.assertTrue(rq.json()["enforced"])
        self.assertEqual(rq.json()["guest_limit"], 3)


if __name__ == "__main__":
    unittest.main()

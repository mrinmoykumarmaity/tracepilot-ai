"""Phase 4 additional meaningful tests: Alembic migration round-trip, analytics edge/filter paths,
provider telemetry scoping, mocked ChromaDB indexing/retrieval caching, and AI status TTL cache."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "shared", ROOT / "backend", ROOT / "worker", str(ROOT)):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from tests._db_isolation import configure_isolated_test_db

from fastapi.testclient import TestClient

from app import db as db_mod
from app.main import create_app
from app.models import Case, EvaluationRun, Job, ProviderMetric, Report
from app.routes import ai as ai_route
from app.routes import analytics as analytics_route
from app.seed import seed_all
from app_worker import rag as rag_mod


class TestPhase4EdgePathsAndMigrations(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp_dir = configure_isolated_test_db("phase4_cov")
        os.environ["AI_ENABLED"] = "false"
        os.environ["AI_PROVIDER"] = "disabled"
        os.environ["CHROMA_PERSIST_DIR"] = str(cls.tmp_dir / "chroma")
        from app.config import get_settings
        get_settings.cache_clear()
        seed_all()
        cls.client = TestClient(create_app())

    def test_alembic_upgrade_downgrade_0003_roundtrip(self) -> None:
        from alembic import command
        from alembic.config import Config

        tmp_db = self.tmp_dir / "mig_test.db"
        cfg = Config(str(ROOT / "backend" / "alembic.ini"))
        cfg.set_main_option("script_location", str(ROOT / "backend" / "alembic"))
        cfg.set_main_option("sqlalchemy.url", f"sqlite:///{tmp_db.as_posix()}")

        prev_url = os.environ.get("DATABASE_URL")
        os.environ["DATABASE_URL"] = f"sqlite:///{tmp_db.as_posix()}"
        from app.config import get_settings
        get_settings.cache_clear()
        try:
            command.upgrade(cfg, "head")
            command.downgrade(cfg, "0002_chat_and_metrics")
            command.upgrade(cfg, "head")
        finally:
            if prev_url is not None:
                os.environ["DATABASE_URL"] = prev_url
            get_settings.cache_clear()

    def test_analytics_filters_provider_metrics_and_file_fallback(self) -> None:
        u1 = self.client.post("/api/v1/sessions/register", json={"login": "cov1@tracepilot.test", "password": "Password123!"}).json()
        h1 = {"Authorization": f"Bearer {u1['access_token']}"}
        now = datetime.now(timezone.utc)

        db = db_mod.SessionLocal()
        try:
            # Create a legacy Phase 3 case (report without anomaly_results row) + metrics
            cid = "INC-LEG-001"
            db.add(
                Case(
                    id=cid,
                    owner_id=u1["user_id"],
                    service="legacy-svc",
                    window_start=now - timedelta(minutes=5),
                    window_end=now,
                    is_sample=True,
                    sample_id="INC-042",
                    created_at=now,
                    expires_at=now + timedelta(days=7),
                )
            )
            db.add(
                Job(
                    case_id=cid,
                    state="completed",
                    stage="completed",
                    deadline_at=now + timedelta(seconds=60),
                    stage_timings_json={"parsing_ms": 100.0, "classification_ms": 20.0},
                )
            )
            db.add(
                Report(
                    case_id=cid,
                    classification="rate_limit",
                    mode="assisted",
                    body_json={
                        "attempts": 50,
                        "failures": 25,
                        "failure_rate_pct": 50.0,
                        "timeline": [{"median_latency_ms": 210.0}],
                        "anomaly_summary": {"severity": "High", "anomaly_count": 2},
                    },
                    versions_json={"rules_version": "r1"},
                )
            )
            db.add(
                ProviderMetric(
                    id="pm-cov-1",
                    case_id=cid,
                    operation="report",
                    provider="groq",
                    model="openai/gpt-oss-20b",
                    mode="assisted",
                    verified=True,
                    is_sample=True,
                    latency_ms=850.0,
                    prompt_tokens=300,
                    completion_tokens=150,
                    total_tokens=450,
                )
            )
            db.add(
                ProviderMetric(
                    id="pm-cov-2",
                    case_id=cid,
                    operation="report",
                    provider="ollama",
                    model="llama3.2",
                    mode="rules_only",
                    verified=False,
                    is_sample=True,
                    latency_ms=None,
                    fallback_reason="model_timeout",
                )
            )
            db.commit()
        finally:
            db.close()

        # Filters: service, severity=Normal (0), date from/to
        ov = self.client.get(
            "/api/v1/analytics/overview",
            params={
                "service": "legacy-svc",
                "from": (now - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "to": (now + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            },
            headers=h1,
        )
        self.assertEqual(ov.status_code, 200)
        self.assertEqual(ov.json()["total_investigations"], 1)
        self.assertEqual(ov.json()["total_anomalies_detected"], 2)

        # severity=Normal returns 0
        ov_norm = self.client.get("/api/v1/analytics/overview", params={"severity": "Normal"}, headers=h1).json()
        self.assertEqual(ov_norm["total_investigations"], 0)

        # Trends picks up timeline median latency fallback
        tr = self.client.get("/api/v1/analytics/trends", headers=h1).json()
        self.assertEqual(tr["points"][0]["avg_latency_ms"], 210.0)

        # Provider performance scoped to mine
        pp = self.client.get("/api/v1/analytics/provider-performance", params={"scope": "mine"}, headers=h1).json()
        self.assertEqual(pp["total_calls"], 2)
        provs = {p["provider"]: p for p in pp["providers"]}
        self.assertEqual(provs["ollama"]["fallback_rate_pct"], 100.0)
        self.assertEqual(provs["groq"]["total_tokens"], 450)

        # Historical comparison on non-existent case -> 404
        self.assertEqual(self.client.get("/api/v1/analytics/historical-comparison/NOPE", headers=h1).status_code, 404)

        # Clear evaluation_runs temporarily to exercise file-backed evaluation fallback
        db = db_mod.SessionLocal()
        try:
            db.query(EvaluationRun).delete()
            db.commit()
        finally:
            db.close()
        ev = self.client.get("/api/v1/analytics/evaluation").json()
        self.assertEqual(ev["source"], "evaluation_files")
        self.assertIsNotNone(ev["classification"])
        self.assertIsNotNone(ev["anomaly"])

    def test_ai_status_ttl_cache_and_rag_mocked_chroma_flow(self) -> None:
        # Exercise TTL cache hit & refresh bypass
        ai_route._STATUS_CACHE["data"] = None
        ai_route._STATUS_CACHE["ts"] = 0.0
        with patch("app_worker.ai_workflow.check_providers_status", return_value={"ai_enabled": False, "cached_check": True}) as mock_chk:
            r1 = self.client.get("/api/v1/ai/status")
            r2 = self.client.get("/api/v1/ai/status")
            r3 = self.client.get("/api/v1/ai/status", params={"refresh": "true"})
            self.assertEqual(r1.status_code, 200)
            self.assertEqual(r2.status_code, 200)
            self.assertEqual(r3.status_code, 200)
            self.assertEqual(mock_chk.call_count, 2)  # r2 served from 10s TTL cache

        # Exercise ChromaDB client caching & mocked semantic indexing/retrieval
        fake_col = MagicMock()
        fake_col.count.return_value = 24
        fake_col.metadata = {"embedding_backend": "ollama:nomic-embed-text"}
        fake_col.query.return_value = {
            "ids": [["R01:v1:s2", "R01:v1:s1"]],
            "distances": [[0.22, 0.30]],
        }
        fake_client = MagicMock()
        fake_client.get_or_create_collection.return_value = fake_col
        fake_client.get_collection.return_value = fake_col

        with tempfile.TemporaryDirectory() as td:
            cdir = Path(td) / "chroma"
            cdir.mkdir()
            old_dir = os.environ.get("CHROMA_PERSIST_DIR")
            os.environ["CHROMA_PERSIST_DIR"] = str(cdir)
            from app.config import get_settings
            get_settings.cache_clear()
            rag_mod._CHROMA_CLIENT_CACHE.clear()
            try:
                with patch("chromadb.PersistentClient", return_value=fake_client) as mock_pc:
                    st = rag_mod.get_chroma_status()
                    self.assertTrue(st["ready"])
                    self.assertEqual(st["chunk_count"], 24)
                    # Second call hits in-process cache
                    _ = rag_mod._make_client(cdir)
                    self.assertEqual(mock_pc.call_count, 1)

                    db = db_mod.SessionLocal()
                    try:
                        with patch.object(rag_mod, "_embed_with_ollama", return_value=[[0.1, 0.2]] * 24):
                            idx_res = rag_mod.index_runbooks_to_chroma(db, force_reindex=True)
                            self.assertEqual(idx_res["status"], "ok")
                            self.assertEqual(idx_res["indexed"], 24)

                        with patch.object(rag_mod, "_embed_with_ollama", return_value=[[0.1, 0.2]]):
                            hits, src = rag_mod.retrieve_runbook_sections(
                                db=db,
                                failure_class="rate_limit",
                                query_text="HTTP 429 retry after",
                                top_k=2,
                                min_similarity=0.5,
                            )
                            self.assertEqual(src, "chroma")
                            self.assertGreaterEqual(len(hits), 1)
                    finally:
                        db.close()
            finally:
                rag_mod._CHROMA_CLIENT_CACHE.clear()
                if old_dir is not None:
                    os.environ["CHROMA_PERSIST_DIR"] = old_dir
                get_settings.cache_clear()


if __name__ == "__main__":
    unittest.main()

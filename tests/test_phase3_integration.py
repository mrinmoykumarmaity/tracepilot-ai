"""Phase 3 integration tests: registration, mixed-upload rejection, 8-agent LangGraph + tracepilot_dual,
persistent chat history, cross-owner 404 isolation, RAG semantic search, provider metrics, and PDF metrics."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "shared", ROOT / "backend", ROOT / "worker", str(ROOT)):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from tests._db_isolation import configure_isolated_test_db

from fastapi.testclient import TestClient

from app import db as db_mod
from app.main import create_app
from app.models import ChatMessageRecord
from app.queue import claim_next_job
from app.seed import seed_all
from app_worker.agents import run_multi_agent_workflow
from app_worker.pipeline import process_claimed_job
from tracepilot_shared.schemas import EvidenceItem, RecommendedAction


class TestPhase3Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        tmp_dir = configure_isolated_test_db("phase3")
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

    def test_registration_duplicate_and_invalid_email(self) -> None:
        r_bad = self.client.post("/api/v1/sessions/register", json={"login": "not-an-email", "password": "Password123!"})
        self.assertEqual(r_bad.status_code, 422)

        r_ok = self.client.post("/api/v1/sessions/register", json={"login": "newdev@tracepilot.test", "password": "Password123!"})
        self.assertEqual(r_ok.status_code, 201)
        self.assertIn("access_token", r_ok.json())

        r_dup = self.client.post("/api/v1/sessions/register", json={"login": "newdev@tracepilot.test", "password": "Password123!"})
        self.assertEqual(r_dup.status_code, 409)

        # Login with newly registered account works
        r_login = self.client.post("/api/v1/sessions", json={"mode": "login", "login": "newdev@tracepilot.test", "password": "Password123!"})
        self.assertEqual(r_login.status_code, 200)

    def test_mixed_sample_and_upload_rejected(self) -> None:
        reg = self.client.post("/api/v1/sessions/register", json={"login": "mixer@tracepilot.test", "password": "Password123!"})
        hdr = {"Authorization": f"Bearer {reg.json()['access_token']}"}
        resp = self.client.post(
            "/api/v1/cases",
            data={"sample_id": "INC-042"},
            files={"log_file": ("spoof.jsonl", b'{"ts":"2026-12-28T10:00:00Z","service":"s","attempt_id":"1","status":200}\n', "application/json")},
            headers=hdr,
        )
        self.assertEqual(resp.status_code, 422)
        self.assertEqual(resp.json()["error_code"], "MIXED_SAMPLE_AND_UPLOAD")

    def test_8_agent_workflow_and_dual_router_privacy(self) -> None:
        ev = [EvidenceItem(ref="E01", kind="aggregate", title="Agg", summary="150 of 200 failed.")]
        acts = [RecommendedAction(code="CHECK_QUOTA", title="Check", summary="Check quota.", source="R01", guide_ref="R01:v1:s2", version="v1", section="2")]
        guides = [{"guide_ref": "R01:v1:s2", "heading": "Checks", "text": "Check quota."}]

        # Private upload with spoofed compare request MUST block Groq & execute EXACTLY ONE local Ollama call
        with patch("app_worker.agents._execute_single_provider") as mock_exec:
            from tracepilot_shared.schemas import ProviderRunResult
            mock_exec.return_value = ProviderRunResult(provider="ollama", model="llama3.2", mode="rules_only", verified=False, fallback_reason="mocked_offline")
            out = run_multi_agent_workflow(
                case_id="INC-PRIV",
                service="private-svc",
                classification="rate_limit",
                is_sample=False,
                verified_builtin_sample=False,
                requested_provider="compare",
                permitted_facts={"attempts": 200, "failures": 150, "successes": 50, "failure_rate_pct": 75.0, "classification": "rate_limit"},
                evidence_items=ev,
                retrieved_guides=guides,
                rag_source="chroma",
                rules_finding="Deterministic finding.",
                rules_actions=acts,
                rules_limitations=["Unknown quota."],
                input_quality_dict={"accepted_rows": 200, "skipped_lines": 0},
                ai_enabled=True,
                budget_seconds=5.0,
            )

        self.assertEqual(len(out["agent_trace"]), 9)
        agent_names = [s.agent for s in out["agent_trace"]]
        for expected in (
            "Incident Investigation Agent",
            "Log Analysis Agent",
            "Network Analysis Agent",
            "Anomaly Detection Agent",
            "RAG Retrieval Agent",
            "Root Cause Analysis Agent",
            "Recommendation Agent",
            "Evidence Verification Agent",
            "Report Generation Agent",
        ):
            self.assertIn(expected, agent_names)
        # Exactly 1 provider call (zero duplicates!), strictly local Ollama, never Groq
        self.assertEqual(mock_exec.call_count, 1)
        self.assertEqual(mock_exec.call_args[0][0], "ollama")
        self.assertEqual(out["dual_router"].notice, "private_local_only")
        self.assertEqual(out["dual_router"].attempts, 200)
        self.assertEqual(out["dual_router"].failed, 150)

    def test_persistent_chat_history_isolation_and_cascade_delete(self) -> None:
        u1 = self.client.post("/api/v1/sessions/register", json={"login": "chat1@tracepilot.test", "password": "Password123!"}).json()
        u2 = self.client.post("/api/v1/sessions/register", json={"login": "chat2@tracepilot.test", "password": "Password123!"}).json()
        h1 = {"Authorization": f"Bearer {u1['access_token']}"}
        h2 = {"Authorization": f"Bearer {u2['access_token']}"}

        c = self.client.post("/api/v1/cases", data={"sample_id": "INC-042", "include_pcap": "true"}, headers=h1)
        self.assertEqual(c.status_code, 202)
        cid = c.json()["id"]
        # Drain queue until our specific case finishes (prior test modules may share SessionLocal in-process)
        for _ in range(10):
            self._run_worker_once()
            st = self.client.get(f"/api/v1/cases/{cid}", headers=h1).json()
            if st.get("state") == "completed":
                break

        # Verify report carries 9-agent trace (Phase 3 core 8 + Phase 4 Anomaly Detection)
        rep_resp = self.client.get(f"/api/v1/cases/{cid}/report", headers=h1)
        self.assertEqual(rep_resp.status_code, 200, rep_resp.text)
        rep = rep_resp.json()
        self.assertEqual(len(rep["agent_trace"]), 9)

        # Ask follow-up question -> persisted in chat_messages
        q = self.client.post(f"/api/v1/cases/{cid}/questions", json={"question": "Why was this classified as throttling?"}, headers=h1)
        self.assertEqual(q.status_code, 200)
        self.assertTrue(q.json()["in_scope"])

        # Fetch persisted chat history
        hist = self.client.get(f"/api/v1/cases/{cid}/messages", headers=h1)
        self.assertEqual(hist.status_code, 200)
        msgs = hist.json()["messages"]
        self.assertEqual(len(msgs), 2)
        self.assertEqual(msgs[0]["role"], "user")
        self.assertEqual(msgs[1]["role"], "assistant")

        # Cross-owner blocked with 404
        self.assertEqual(self.client.get(f"/api/v1/cases/{cid}/messages", headers=h2).status_code, 404)

        # AI metrics endpoint returns valid structure without secrets
        metrics = self.client.get("/api/v1/ai/metrics")
        self.assertEqual(metrics.status_code, 200)
        raw_m = json.dumps(metrics.json())
        self.assertNotIn("gsk_", raw_m)

        # RAG semantic search endpoint works
        rag = self.client.get("/api/v1/ai/rag/search", params={"q": "HTTP 429 quota", "failure_class": "rate_limit"})
        self.assertEqual(rag.status_code, 200)
        self.assertGreaterEqual(rag.json()["count"], 1)

        # Delete case immediately hides chat history
        self.assertEqual(self.client.delete(f"/api/v1/cases/{cid}", headers=h1).status_code, 202)
        self.assertEqual(self.client.get(f"/api/v1/cases/{cid}/messages", headers=h1).status_code, 404)


if __name__ == "__main__":
    unittest.main()

"""Meaningful unit tests boosting coverage above 80% across chatbot, AI routing, RAG, PDF metrics, and redaction."""

from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "shared", ROOT / "backend", ROOT / "worker", str(ROOT)):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from tests._db_isolation import configure_isolated_test_db

from app import db as db_mod
from app.main import create_app
from app.seed import seed_all
from app_worker.ai_workflow import _extract_json_object, _resolve_route, run_explanation_workflow
from app_worker.qa import _deterministic_answer, answer_case_question
from app_worker.rag import get_chroma_status
from tracepilot_shared.pdf_report import render_report_pdf
from tracepilot_shared.redaction import PeerAliasRegistry, is_ip_address
from tracepilot_shared.schemas import (
    AgentTraceStep,
    ChatMessage,
    EvidenceItem,
    InputQuality,
    ProviderRunResult,
    RecommendedAction,
    ReportVersions,
    TokenUsage,
    VerifiedReport,
)


def _sample_report(classification: str = "rate_limit", is_sample: bool = True) -> VerifiedReport:
    return VerifiedReport(
        case_id="INC-COV",
        service="support-bot",
        is_sample=is_sample,
        sample_id="INC-042" if is_sample else None,
        window_start="2026-12-28T10:00:00Z",
        window_end="2026-12-28T10:05:00Z",
        classification=classification,
        classification_label="Rate Limiting (HTTP 429)",
        mode="assisted",
        attempts=200,
        failures=150 if classification != "healthy" else 0,
        successes=50 if classification != "healthy" else 200,
        failure_rate_pct=75.0 if classification != "healthy" else 0.0,
        first_affected_minute="10:01" if classification != "healthy" else None,
        finding="150 of 200 attempts returned HTTP 429.",
        root_cause_explanation="Provider quota was exceeded beginning at 10:01 UTC.",
        evidence=[
            EvidenceItem(ref="E01", kind="aggregate", title="Aggregate", summary="150 of 200 failed."),
            EvidenceItem(ref="E02", kind="log_line", title="Line 58", summary="a-058 HTTP 429 Retry-After 30s."),
            EvidenceItem(ref="E03", kind="pcap_context", title="PCAP", summary="TCP SYN at 10:01:24Z; cannot infer HTTP status."),
        ],
        actions=[
            RecommendedAction(
                code="CHECK_QUOTA",
                title="Check quota",
                summary="Check quota and wait 30s.",
                source="R01",
                guide_ref="R01:v1:s2",
                version="v1",
                section="2",
            )
        ] if classification == "rate_limit" else [],
        limitations=["Exact quota unknown."],
        input_quality=InputQuality(total_lines=200, accepted_rows=200),
        ai_latency_ms=1200.0,
        ai_usage=TokenUsage(prompt_tokens=400, completion_tokens=200, total_tokens=600),
        ai_runs=[
            ProviderRunResult(
                provider="groq",
                model="openai/gpt-oss-20b",
                mode="assisted",
                verified=True,
                finding="HTTP 429 burst.",
                root_cause_explanation="Quota hit.",
                evidence_ids=["E01"],
                guide_refs=["R01:v1:s2"],
                latency_ms=1200.0,
                usage=TokenUsage(prompt_tokens=400, completion_tokens=200, total_tokens=600),
            ),
            ProviderRunResult(
                provider="ollama",
                model="llama3.2",
                mode="rules_only",
                verified=False,
                fallback_reason="model_timeout",
                error="Timed out.",
            ),
        ],
        agent_trace=[
            AgentTraceStep(agent="Incident Investigation Agent", status="completed", duration_ms=1.2, summary="ok", output_schema="Facts"),
            AgentTraceStep(agent="Report Generation Agent", status="completed", duration_ms=0.8, summary="ok", output_schema="VerifiedReport"),
        ],
        versions=ReportVersions(rules_version="v1", prompt_version="v1", index_version="chroma", runbook_version="v1", ai_provider="groq", ai_model="openai/gpt-oss-20b"),
        created_at="2026-12-28T10:06:00Z",
    )


class TestCoverageBoost(unittest.TestCase):
    def test_deterministic_chatbot_all_intents(self) -> None:
        rep = _sample_report()
        for q, expected_ref in [
            ("Why was this classified as rate_limit?", "E01"),
            ("What does the packet capture show?", "E03"),
            ("What should I check next for retry?", "E02"),
            ("When did the first minute spike start?", "E01"),
            ("Show representative log line E02", "E02"),
            ("Summarize the overall incident status", "E01"),
        ]:
            ans, evs, _ = _deterministic_answer(rep, q)
            self.assertTrue(len(ans) > 10)
            self.assertIn(expected_ref, evs)

    def test_chatbot_hybrid_routing_compare_and_fallback(self) -> None:
        rep = _sample_report(is_sample=True)
        os.environ["AI_ENABLED"] = "true"
        os.environ["GROQ_ENABLED"] = "true"
        os.environ["GROQ_API_KEY"] = "test-placeholder-key"
        from app.config import get_settings
        get_settings.cache_clear()

        with patch("app_worker.ai_workflow._call_groq_chat", return_value=("Groq saw HTTP 429 in E01 and R01:v1:s2.", TokenUsage(prompt_tokens=50, completion_tokens=20, total_tokens=70), 120.0)), \
             patch("app_worker.ai_workflow._call_ollama_chat", return_value=("Ollama confirms E01 rate limit.", TokenUsage(prompt_tokens=45, completion_tokens=15, total_tokens=60), 800.0)):
            res_cmp = answer_case_question(rep, "Why did failures happen?", requested_provider="compare", history=[ChatMessage(role="user", content="hi")])
            self.assertEqual(res_cmp.mode, "assisted")
            self.assertEqual(len(res_cmp.variants), 2)

        with patch("app_worker.ai_workflow._call_groq_chat", side_effect=httpx.ReadTimeout("timeout")), \
             patch("app_worker.ai_workflow._call_ollama_chat", return_value=("Ollama fallback answer citing E01.", TokenUsage(prompt_tokens=40, completion_tokens=12, total_tokens=52), 450.0)):
            res_fb = answer_case_question(rep, "Why did failures happen?", requested_provider="groq")
            self.assertEqual(res_fb.provider, "ollama")
            self.assertIn("fallback_ollama", res_fb.fallback_reason or "")

        # Private case must never invoke Groq
        priv = _sample_report(is_sample=False)
        with patch("app_worker.ai_workflow._call_groq_chat") as m_groq, \
             patch("app_worker.ai_workflow._call_ollama_chat", side_effect=httpx.ConnectError("offline")):
            res_priv = answer_case_question(priv, "Why did failures happen?", requested_provider="groq")
            m_groq.assert_not_called()
            self.assertEqual(res_priv.mode, "rules_only")
            self.assertIn("groq_blocked_for_private_data", res_priv.fallback_reason or "")

        os.environ["AI_ENABLED"] = "false"
        get_settings.cache_clear()

    def test_compare_workflow_and_route_helpers(self) -> None:
        self.assertEqual(_resolve_route({"ai_enabled": False}), "disabled")
        self.assertEqual(_resolve_route({"ai_enabled": True, "is_sample": False, "requested_provider": "compare", "groq_enabled": True, "groq_api_key": "x"}), "ollama")
        self.assertEqual(_resolve_route({"ai_enabled": True, "is_sample": True, "requested_provider": "auto", "groq_enabled": True, "groq_api_key": "x"}), "groq")
        self.assertEqual(_resolve_route({"ai_enabled": True, "is_sample": True, "requested_provider": "compare", "groq_enabled": True, "groq_api_key": "x"}), "compare")
        self.assertEqual(_extract_json_object('```json\n{"a": 1}\n```'), '{"a": 1}')

        ev = [EvidenceItem(ref="E01", kind="aggregate", title="Agg", summary="ok")]
        guides = [{"guide_ref": "R01:v1:s2", "heading": "Checks", "text": "Check quota"}]
        good_json = json.dumps({"classification": "rate_limit", "finding": "HTTP 429.", "root_cause_explanation": "Quota.", "evidence_ids": ["E01"], "action_codes": ["CHECK_QUOTA"], "guide_refs": ["R01:v1:s2"], "limitations": []})
        with patch("app_worker.ai_workflow._call_groq", return_value=(good_json, TokenUsage(prompt_tokens=10, completion_tokens=10, total_tokens=20), 50.0)), \
             patch("app_worker.ai_workflow._call_ollama", return_value=(good_json, TokenUsage(prompt_tokens=10, completion_tokens=10, total_tokens=20), 100.0)):
            os.environ["GROQ_ENABLED"] = "true"
            os.environ["GROQ_API_KEY"] = "local-test-key"
            from app.config import get_settings
            get_settings.cache_clear()
            out = run_explanation_workflow("rate_limit", True, {}, ev, guides, "rules", [], [], ai_enabled=True, ai_provider="compare")
            self.assertEqual(len(out["ai_runs"]), 2)
            self.assertEqual(out["mode"], "assisted")

    def test_pdf_renders_comparison_metrics_and_agent_trace(self) -> None:
        pdf = render_report_pdf(_sample_report())
        self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertGreater(len(pdf), 3000)

    def test_peer_alias_registry_and_ip_check(self) -> None:
        reg = PeerAliasRegistry()
        a1 = reg.alias("192.0.2.10")
        a2 = reg.alias("api.example")
        self.assertTrue(reg.has_raw("192.0.2.10"))
        self.assertEqual(reg.lookup_alias("api.example"), a2)
        rev = reg.reverse_map()
        self.assertEqual(rev[a1], "redacted-ip")
        self.assertEqual(rev[a2], "redacted-host")
        self.assertTrue(is_ip_address("192.0.2.10"))
        self.assertFalse(is_ip_address("api.example"))

    def test_chroma_status_clean(self) -> None:
        st = get_chroma_status()
        self.assertIn("installed", st)
        self.assertIn("chunk_count", st)

    def test_ai_status_and_reanalyze_endpoints(self) -> None:
        configure_isolated_test_db("cov_api")
        os.environ["AI_ENABLED"] = "false"
        from app.config import get_settings
        get_settings.cache_clear()
        seed_all()
        from fastapi.testclient import TestClient
        client = TestClient(create_app())

        st = client.get("/api/v1/ai/status")
        self.assertEqual(st.status_code, 200)
        self.assertNotIn("gsk_", json.dumps(st.json()))

        reg = client.post("/api/v1/sessions/register", json={"login": "reana@test.local", "password": "Password123!"}).json()
        hdr = {"Authorization": f"Bearer {reg['access_token']}"}
        created = client.post("/api/v1/cases", data={"sample_id": "INC-042"}, headers=hdr).json()
        cid = created["id"]

        db = db_mod.SessionLocal()
        try:
            from app.queue import claim_next_job
            from app_worker.pipeline import process_claimed_job
            job = claim_next_job(db)
            if job:
                process_claimed_job(db, job.case_id, job.lease_token or "")
        finally:
            db.close()

        re_resp = client.post(f"/api/v1/cases/{cid}/analyze", json={"provider": "ollama"}, headers=hdr)
        self.assertEqual(re_resp.status_code, 200)
        self.assertEqual(len(re_resp.json()["agent_trace"]), 8)


if __name__ == "__main__":
    unittest.main()

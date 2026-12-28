"""Phase 5.1 comprehensive coverage tests across AI workflow, queue, PCAP, logs, monitoring, agents, and ML experiments.

All external network calls (Ollama / Groq HTTP) are mocked strictly inside these unit tests.
Live Ollama benchmarks and Docker/MySQL integration checks run separately.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "shared", ROOT / "backend", ROOT / "worker"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db import Base
from app.models import Case, Citation, Evidence, Job, Report, User
from app.queue import (
    claim_next_job,
    compute_backoff_seconds,
    count_active_cases_for_owner,
    fail_job_atomic,
    publish_report_atomic,
    renew_lease,
    update_job_stage,
)
from app.routes import monitoring as monitoring_routes
from app_worker import agents as agents_mod
from app_worker import ai_workflow as wf
from tracepilot_shared.ml import experiments as exp_mod
from tracepilot_shared.parser_log import LogValidationError, parse_jsonl_file, parse_utc_timestamp, validate_log_bytes_header
from tracepilot_shared.parser_pcap import PcapValidationError, parse_classic_pcap, validate_pcap_header
from tracepilot_shared.schemas import EvidenceItem, InputQuality, RecommendedAction, TokenUsage


def _sample_evidence() -> list[EvidenceItem]:
    return [
        EvidenceItem(ref="E01", kind="aggregate", title="Aggregate", summary="150/200 failed with 429."),
        EvidenceItem(ref="E02", kind="log_line", title="Line 58", summary="HTTP 429 retry_after_s=30."),
    ]


def _sample_guides() -> list[dict]:
    return [{"guide_ref": "R01:v1:s2", "heading": "Immediate Checks", "text": "Honor Retry-After headers.", "embedding_backend": "test"}]


def _sample_actions() -> list[RecommendedAction]:
    return [
        RecommendedAction(
            code="CHECK_QUOTA",
            title="Honor Retry-After",
            summary="Reduce concurrency and add jittered exponential backoff.",
            source="runbook",
            guide_ref="R01:v1:s2",
            version="v1",
            section="s2",
        )
    ]


def _valid_draft_json(classification: str = "rate_limit", action_codes: list[str] | None = None, ev: list[str] | None = None, guides: list[str] | None = None) -> str:
    return json.dumps({
        "classification": classification,
        "finding": "150 of 200 requests failed with HTTP 429.",
        "root_cause_explanation": "Upstream rate limit exceeded in E01 and E02.",
        "evidence_ids": ev if ev is not None else ["E01", "E02"],
        "action_codes": action_codes if action_codes is not None else ["CHECK_QUOTA"],
        "guide_refs": guides if guides is not None else ["R01:v1:s2"],
        "limitations": ["No client retry queue telemetry available."],
    })


def _make_httpx_resp(status_code: int, payload: dict) -> httpx.Response:
    req = httpx.Request("POST", "https://example.invalid/endpoint")
    return httpx.Response(status_code=status_code, json=payload, request=req)


class TestAIWorkflowBranches(unittest.TestCase):
    def test_extract_json_object_variants(self) -> None:
        self.assertEqual(wf._extract_json_object('```json\n{"a": 1}\n```'), '{"a": 1}')
        self.assertEqual(wf._extract_json_object('Preamble text {"b": 2} trailing'), '{"b": 2}')
        self.assertEqual(wf._extract_json_object("no braces here"), "no braces here")

    def test_validate_ai_draft_all_rejections(self) -> None:
        valid_ev = {"E01", "E02"}
        valid_guides = {"R01:v1:s2"}

        # Invalid JSON
        d, err = wf.validate_ai_draft("not json", "rate_limit", valid_ev, valid_guides)
        self.assertIsNone(d)
        self.assertEqual(err, "invalid_json_output")

        # Schema error (missing required fields)
        d, err = wf.validate_ai_draft('{"classification": "rate_limit"}', "rate_limit", valid_ev, valid_guides)
        self.assertIsNone(d)
        self.assertEqual(err, "schema_validation_failed")

        # Classification mismatch
        d, err = wf.validate_ai_draft(_valid_draft_json(classification="timeout"), "rate_limit", valid_ev, valid_guides)
        self.assertIsNone(d)
        self.assertEqual(err, "classification_mismatch")

        # Fabricated evidence ref
        d, err = wf.validate_ai_draft(_valid_draft_json(ev=["E99"]), "rate_limit", valid_ev, valid_guides)
        self.assertIsNone(d)
        self.assertEqual(err, "fabricated_evidence_ref:E99")

        # Fabricated guide ref
        d, err = wf.validate_ai_draft(_valid_draft_json(guides=["R99:v1:s1"]), "rate_limit", valid_ev, valid_guides)
        self.assertIsNone(d)
        self.assertEqual(err, "fabricated_guide_ref:R99:v1:s1")

        # Unauthorized action code
        d, err = wf.validate_ai_draft(_valid_draft_json(action_codes=["restart_everything"]), "rate_limit", valid_ev, valid_guides)
        self.assertIsNone(d)
        self.assertEqual(err, "unauthorized_action_code:restart_everything")

        # Valid fenced JSON passes
        d, err = wf.validate_ai_draft(f"```json\n{_valid_draft_json()}\n```", "rate_limit", valid_ev, valid_guides)
        self.assertIsNone(err)
        self.assertIsNotNone(d)
        self.assertEqual(d.evidence_ids, ["E01", "E02"])

    def test_call_ollama_and_chat_mocked(self) -> None:
        mock_client = MagicMock()
        mock_client.__enter__.return_value = mock_client
        mock_client.post.return_value = _make_httpx_resp(200, {
            "response": _valid_draft_json(),
            "prompt_eval_count": 120,
            "eval_count": 80,
        })
        with patch("app_worker.ai_workflow.httpx.Client", return_value=mock_client):
            txt, usage, lat = wf._call_ollama("prompt", "http://localhost:11434", "llama3.2", 5.0)
        self.assertIn("rate_limit", txt)
        self.assertEqual(usage.total_tokens, 200)
        self.assertGreaterEqual(lat, 0.0)

        mock_client.post.return_value = _make_httpx_resp(200, {
            "message": {"content": "hello"},
            "prompt_eval_count": 10,
            "eval_count": 5,
        })
        with patch("app_worker.ai_workflow.httpx.Client", return_value=mock_client):
            txt, usage, _ = wf._call_ollama_chat("u", "s", "http://localhost:11434", "llama3.2", 5.0)
        self.assertEqual(txt, "hello")
        self.assertEqual(usage.total_tokens, 15)

    def test_call_groq_missing_key_400_retry_and_chat(self) -> None:
        with self.assertRaises(ValueError):
            wf._call_groq("prompt", "   ", "openai/gpt-oss-20b", 5.0)

        mock_client = MagicMock()
        mock_client.__enter__.return_value = mock_client
        mock_client.post.side_effect = [
            _make_httpx_resp(400, {"error": {"message": "unsupported response_format"}}),
            _make_httpx_resp(200, {
                "choices": [{"message": {"content": _valid_draft_json()}}],
                "usage": {"prompt_tokens": 50, "completion_tokens": 40, "total_tokens": 90},
            }),
        ]
        with patch("app_worker.ai_workflow.httpx.Client", return_value=mock_client):
            txt, usage, _ = wf._call_groq("prompt", "gsk_test", "openai/gpt-oss-20b", 5.0, json_mode=True)
        self.assertIn("rate_limit", txt)
        self.assertEqual(usage.total_tokens, 90)
        self.assertEqual(mock_client.post.call_count, 2)

        mock_client.post.side_effect = None
        mock_client.post.return_value = _make_httpx_resp(200, {
            "choices": [{"message": {"content": "chat reply"}}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20},
        })
        with patch("app_worker.ai_workflow.httpx.Client", return_value=mock_client):
            txt, usage, _ = wf._call_groq_chat("hi", "sys", "gsk_test", "openai/gpt-oss-20b", 5.0)
        self.assertEqual(txt, "chat reply")
        self.assertEqual(usage.total_tokens, 20)

    def test_execute_single_provider_errors_and_privacy(self) -> None:
        base_state: wf.HybridWorkflowState = {
            "classification": "rate_limit",
            "is_sample": False,
            "permitted_facts": {"attempts": 10, "failures": 8},
            "evidence_items": _sample_evidence(),
            "retrieved_guides": _sample_guides(),
            "groq_enabled": True,
            "groq_api_key": "gsk_test",
            "groq_model": "openai/gpt-oss-20b",
            "ollama_base_url": "http://localhost:11434",
            "ollama_model": "llama3.2",
            "timeout_s": 2.0,
        }
        # Private data hard block on Groq
        r = wf._execute_single_provider("groq", base_state)
        self.assertFalse(r.verified)
        self.assertEqual(r.fallback_reason, "groq_blocked_for_private_data")

        # Unconfigured Groq
        s_sample = {**base_state, "is_sample": True, "groq_enabled": False}
        self.assertEqual(wf._execute_single_provider("groq", s_sample).fallback_reason, "groq_disabled_or_unconfigured")

        # Groq timeout, HTTP 503, generic exception
        s_on = {**base_state, "is_sample": True}
        with patch("app_worker.ai_workflow._call_groq", side_effect=httpx.ReadTimeout("timeout")):
            self.assertEqual(wf._execute_single_provider("groq", s_on).fallback_reason, "model_timeout")
        with patch("app_worker.ai_workflow._call_groq", side_effect=httpx.HTTPStatusError("err", request=httpx.Request("POST", "https://x"), response=_make_httpx_resp(503, {}))):
            self.assertEqual(wf._execute_single_provider("groq", s_on).fallback_reason, "groq_http_503")
        with patch("app_worker.ai_workflow._call_groq", side_effect=RuntimeError("boom")):
            self.assertEqual(wf._execute_single_provider("groq", s_on).fallback_reason, "model_unavailable:RuntimeError")

        # Ollama timeout, HTTP 500, generic exception, validation rejection
        with patch("app_worker.ai_workflow._call_ollama", side_effect=httpx.ReadTimeout("timeout")):
            self.assertEqual(wf._execute_single_provider("ollama", s_on).fallback_reason, "model_timeout")
        with patch("app_worker.ai_workflow._call_ollama", side_effect=httpx.HTTPStatusError("err", request=httpx.Request("POST", "http://x"), response=_make_httpx_resp(500, {}))):
            self.assertEqual(wf._execute_single_provider("ollama", s_on).fallback_reason, "ollama_http_500")
        with patch("app_worker.ai_workflow._call_ollama", side_effect=ConnectionError("down")):
            self.assertEqual(wf._execute_single_provider("ollama", s_on).fallback_reason, "model_unavailable:ConnectionError")
        with patch("app_worker.ai_workflow._call_ollama", return_value=("bad json", TokenUsage(), 12.0)):
            rej = wf._execute_single_provider("ollama", s_on)
            self.assertFalse(rej.verified)
            self.assertEqual(rej.fallback_reason, "validation_rejected:invalid_json_output")

    def test_hybrid_workflow_routes_and_compare(self) -> None:
        fake_settings = SimpleNamespace(
            ollama_base_url="http://localhost:11434",
            ollama_model="llama3.2",
            groq_enabled=True,
            groq_api_key="gsk_test",
            groq_model="openai/gpt-oss-20b",
            ai_timeout_seconds=5,
        )
        ok_draft = _valid_draft_json()
        with patch("app.config.get_settings", return_value=fake_settings):
            # Groq -> Ollama fallback
            with patch("app_worker.ai_workflow._call_groq", side_effect=httpx.ReadTimeout("t")), \
                 patch("app_worker.ai_workflow._call_ollama", return_value=(ok_draft, TokenUsage(total_tokens=100), 40.0)):
                res = wf.run_explanation_workflow(
                    classification="rate_limit",
                    is_sample=True,
                    permitted_facts={"attempts": 20, "failures": 15},
                    evidence_items=_sample_evidence(),
                    retrieved_guides=_sample_guides(),
                    rules_finding="rules finding",
                    rules_actions=_sample_actions(),
                    rules_limitations=["base lim"],
                    ai_enabled=True,
                    ai_provider="groq",
                )
            self.assertEqual(res["mode"], "assisted")
            self.assertEqual(res["ai_provider"], "ollama")
            self.assertIn("fallback_ollama", res["fallback_reason"])

            # Compare both: groq fails, ollama succeeds
            with patch("app_worker.ai_workflow._call_groq", side_effect=RuntimeError("down")), \
                 patch("app_worker.ai_workflow._call_ollama", return_value=(ok_draft, TokenUsage(total_tokens=90), 30.0)):
                res = wf.run_explanation_workflow(
                    classification="rate_limit",
                    is_sample=True,
                    permitted_facts={"attempts": 20, "failures": 15},
                    evidence_items=_sample_evidence(),
                    retrieved_guides=_sample_guides(),
                    rules_finding="rules finding",
                    rules_actions=_sample_actions(),
                    rules_limitations=["base lim"],
                    ai_enabled=True,
                    ai_provider="compare",
                )
            self.assertEqual(res["ai_provider"], "ollama")
            self.assertIn("groq_compare_fallback_ollama", res["fallback_reason"])

            # Compare both: groq succeeds, ollama fails
            with patch("app_worker.ai_workflow._call_groq", return_value=(ok_draft, TokenUsage(total_tokens=80), 20.0)), \
                 patch("app_worker.ai_workflow._call_ollama", side_effect=RuntimeError("down")):
                res = wf.run_explanation_workflow(
                    classification="rate_limit",
                    is_sample=True,
                    permitted_facts={"attempts": 20, "failures": 15},
                    evidence_items=_sample_evidence(),
                    retrieved_guides=_sample_guides(),
                    rules_finding="rules finding",
                    rules_actions=_sample_actions(),
                    rules_limitations=["base lim"],
                    ai_enabled=True,
                    ai_provider="compare",
                )
            self.assertEqual(res["ai_provider"], "groq")
            self.assertIn("ollama_compare_error", res["fallback_reason"])

            # Compare both: both fail -> rules_only
            with patch("app_worker.ai_workflow._call_groq", side_effect=RuntimeError("g")), \
                 patch("app_worker.ai_workflow._call_ollama", side_effect=RuntimeError("o")):
                res = wf.run_explanation_workflow(
                    classification="rate_limit",
                    is_sample=True,
                    permitted_facts={"attempts": 20, "failures": 15},
                    evidence_items=_sample_evidence(),
                    retrieved_guides=_sample_guides(),
                    rules_finding="rules finding",
                    rules_actions=_sample_actions(),
                    rules_limitations=["base lim"],
                    ai_enabled=True,
                    ai_provider="compare",
                )
            self.assertEqual(res["mode"], "rules_only")
            self.assertIn("compare_failed", res["fallback_reason"])

            # LangGraph compile error exercises manual fallback path
            with patch("app_worker.ai_workflow._build_hybrid_graph", side_effect=RuntimeError("lg")), \
                 patch("app_worker.ai_workflow._call_ollama", return_value=(ok_draft, TokenUsage(total_tokens=50), 10.0)):
                res = wf.run_explanation_workflow(
                    classification="rate_limit",
                    is_sample=False,
                    permitted_facts={"attempts": 20, "failures": 15},
                    evidence_items=_sample_evidence(),
                    retrieved_guides=_sample_guides(),
                    rules_finding="rules finding",
                    rules_actions=_sample_actions(),
                    rules_limitations=["base lim"],
                    ai_enabled=True,
                    ai_provider="groq",
                )
            self.assertEqual(res["ai_provider"], "ollama")

            # Direct disabled path
            self.assertEqual(wf._resolve_route({"ai_enabled": True, "requested_provider": "disabled"}), "disabled")

    def test_check_providers_status_reachable_and_unreachable(self) -> None:
        fake_settings = SimpleNamespace(
            ai_enabled=True,
            ai_provider="auto",
            ai_timeout_seconds=10,
            ollama_base_url="http://localhost:11434",
            ollama_model="llama3.2",
            ollama_embed_model="nomic-embed-text",
            groq_enabled=True,
            groq_configured=True,
            groq_api_key="gsk_secret",
            groq_model="openai/gpt-oss-20b",
        )
        mock_client = MagicMock()
        mock_client.__enter__.return_value = mock_client
        mock_client.get.side_effect = [
            _make_httpx_resp(200, {"models": [{"name": "llama3.2:latest"}, {"name": "nomic-embed-text:latest"}]}),
            _make_httpx_resp(200, {"data": []}),
        ]
        with patch("app.config.get_settings", return_value=fake_settings), \
             patch("app_worker.ai_workflow.httpx.Client", return_value=mock_client), \
             patch("app_worker.rag.get_chroma_status", return_value={"available": True, "chunks": 24}):
            st = wf.check_providers_status()
        self.assertTrue(st["ollama"]["reachable"])
        self.assertTrue(st["ollama"]["model_available"])
        self.assertTrue(st["groq"]["reachable"])
        self.assertNotIn("gsk_secret", json.dumps(st))

        # Unreachable Ollama + Groq HTTP 401
        mock_client.get.side_effect = [
            ConnectionError("down"),
            httpx.HTTPStatusError("unauth", request=httpx.Request("GET", "https://api.groq.com"), response=_make_httpx_resp(401, {})),
        ]
        with patch("app.config.get_settings", return_value=fake_settings), \
             patch("app_worker.ai_workflow.httpx.Client", return_value=mock_client), \
             patch("app_worker.rag.get_chroma_status", return_value={"available": False}):
            st = wf.check_providers_status()
        self.assertFalse(st["ollama"]["reachable"])
        self.assertEqual(st["groq"]["error"], "HTTP 401")

        # Groq generic exception & unconfigured branch
        mock_client.get.side_effect = [ConnectionError("down"), RuntimeError("net")]
        with patch("app.config.get_settings", return_value=fake_settings), \
             patch("app_worker.ai_workflow.httpx.Client", return_value=mock_client), \
             patch("app_worker.rag.get_chroma_status", return_value={"available": False}):
            st = wf.check_providers_status()
        self.assertIn("Unreachable", st["groq"]["error"])

        fake_settings.groq_configured = False
        mock_client.get.side_effect = [ConnectionError("down")]
        with patch("app.config.get_settings", return_value=fake_settings), \
             patch("app_worker.ai_workflow.httpx.Client", return_value=mock_client), \
             patch("app_worker.rag.get_chroma_status", return_value={"available": False}):
            st = wf.check_providers_status()
        self.assertEqual(st["groq"]["error"], "Disabled or API key missing")


class TestQueueReliabilityBranches(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "queue_test.db"
        self.engine = create_engine(f"sqlite:///{self.db_path}", future=True)
        Base.metadata.create_all(self.engine)
        self.SessionLocal = sessionmaker(bind=self.engine, future=True)
        self.db = self.SessionLocal()
        self.user = User(id="u1", login="q@example.com", password_hash="hash")
        self.db.add(self.user)
        self.db.commit()

    def tearDown(self) -> None:
        self.db.close()
        self.engine.dispose()
        self.tmp.cleanup()

    def _add_case_job(self, cid: str, state: str = "queued", tries: int = 0, deadline_delta_s: int = 60, lease_delta_s: int | None = None, lease_token: str | None = None) -> None:
        now = datetime.now(timezone.utc)
        self.db.add(Case(
            id=cid,
            owner_id="u1",
            service="svc",
            is_sample=True,
            window_start=now - timedelta(minutes=10),
            window_end=now,
            expires_at=now + timedelta(days=7),
        ))
        self.db.add(Job(
            case_id=cid,
            state=state,
            stage=state,
            tries=tries,
            deadline_at=now + timedelta(seconds=deadline_delta_s),
            lease_expires_at=(now + timedelta(seconds=lease_delta_s)) if lease_delta_s is not None else None,
            lease_token=lease_token,
        ))
        self.db.commit()

    def test_backoff_and_active_count(self) -> None:
        self.assertEqual(compute_backoff_seconds(1), 2.0)
        self.assertEqual(compute_backoff_seconds(2), 4.0)
        self.assertEqual(compute_backoff_seconds(10), 15.0)
        self._add_case_job("c-act", state="queued")
        self.assertEqual(count_active_cases_for_owner(self.db, "u1"), 1)

    def test_deadline_exceeded_and_retry_exhausted(self) -> None:
        self._add_case_job("c-dead", state="running", tries=1, deadline_delta_s=-10, lease_delta_s=-5, lease_token="t1")
        self._add_case_job("c-exh", state="running", tries=2, deadline_delta_s=60, lease_delta_s=-5, lease_token="t2")
        claimed = claim_next_job(self.db)
        self.assertIsNone(claimed)
        dead = self.db.get(Job, "c-dead")
        exh = self.db.get(Job, "c-exh")
        self.assertEqual(dead.error_code, "JOB_DEADLINE_EXCEEDED")
        self.assertEqual(exh.error_code, "LEASE_RETRY_EXHAUSTED")

    def test_mysql_claim_branch_mocked(self) -> None:
        self._add_case_job("c-my", state="queued")
        fake_settings = SimpleNamespace(is_mysql=True, job_lease_seconds=15)
        with patch("app.queue.get_settings", return_value=fake_settings):
            # SQLite doesn't support SKIP LOCKED syntax; capture & execute without failing by inspecting select
            orig_scalar = self.db.scalar

            def _shim_scalar(stmt, *args, **kwargs):
                stmt._for_update_arg = None
                return orig_scalar(stmt, *args, **kwargs)

            with patch.object(self.db, "scalar", side_effect=_shim_scalar):
                job = claim_next_job(self.db)
        self.assertIsNotNone(job)
        self.assertEqual(job.case_id, "c-my")
        self.assertEqual(job.state, "running")
        self.assertEqual(job.tries, 1)

    def test_renew_update_publish_fail_edge_paths(self) -> None:
        self._add_case_job("c-pub", state="running", tries=1, deadline_delta_s=60, lease_delta_s=15, lease_token="tok-ok")
        self.assertFalse(renew_lease(self.db, "missing", "tok-ok"))
        self.assertTrue(update_job_stage(self.db, "c-pub", "tok-ok", "analyzing", quality_json={"ok": True}))

        # Wrong token rejected on publish & fail
        self.assertFalse(publish_report_atomic(
            self.db, "c-pub", "wrong-tok", {}, "rate_limit", "rules_only", {}, {}, [], [], {},
        ))
        self.assertFalse(fail_job_atomic(self.db, "c-pub", "wrong-tok", "ERR", "msg"))

        # Expired lease rejected on publish
        job = self.db.get(Job, "c-pub")
        job.lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
        self.db.commit()
        self.assertFalse(publish_report_atomic(
            self.db, "c-pub", "tok-ok", {}, "rate_limit", "rules_only", {}, {}, [], [], {},
        ))

        # Valid lease publishes once, duplicate rejected
        job = self.db.get(Job, "c-pub")
        job.lease_expires_at = datetime.now(timezone.utc) + timedelta(seconds=30)
        self.db.commit()
        ev = Evidence(case_id="c-pub", ref="E01", kind="aggregate", title="Agg", summary="10/10", locator_json={}, safe_facts_json={})
        cit = Citation(case_id="c-pub", ordinal=1, evidence_ref="E01", guide_ref=None, claim_id="claim-1")
        ok = publish_report_atomic(
            self.db, "c-pub", "tok-ok", {"finding": "f"}, "rate_limit", "rules_only", {"v": 1}, {"ok": True}, [ev], [cit], {"total_ms": 12.0},
        )
        self.assertTrue(ok)
        self.assertFalse(publish_report_atomic(
            self.db, "c-pub", "tok-ok", {"finding": "dup"}, "rate_limit", "rules_only", {"v": 1}, {"ok": True}, [], [], {"total_ms": 12.0},
        ))

        # Fail job atomic happy path
        self._add_case_job("c-fail", state="running", tries=1, deadline_delta_s=60, lease_delta_s=15, lease_token="tok-f")
        self.assertTrue(fail_job_atomic(self.db, "c-fail", "tok-f", "TEST_ERR", "boom", quality_json={"bad": True}))
        self.assertEqual(self.db.get(Job, "c-fail").error_code, "TEST_ERR")


class TestPcapAndLogParsers(unittest.TestCase):
    def test_pcap_validation_errors(self) -> None:
        with self.assertRaises(PcapValidationError) as ctx:
            validate_pcap_header(b"ab")
        self.assertEqual(ctx.exception.error_code, "PCAP_TRUNCATED")

        with self.assertRaises(PcapValidationError) as ctx:
            validate_pcap_header(b"PK\x03\x04more")
        self.assertEqual(ctx.exception.error_code, "ARCHIVE_REJECTED")

        with self.assertRaises(PcapValidationError) as ctx:
            validate_pcap_header(b"\x0a\x0d\x0d\x0a1234")
        self.assertEqual(ctx.exception.error_code, "PCAPNG_REJECTED")

        with self.assertRaises(PcapValidationError) as ctx:
            validate_pcap_header(b"NOT_A_PCAP_HEADER_DATA!!")
        self.assertEqual(ctx.exception.error_code, "INVALID_PCAP")

        with self.assertRaises(PcapValidationError) as ctx:
            parse_classic_pcap(Path("does_not_exist_12345.pcap"))
        self.assertEqual(ctx.exception.error_code, "PCAP_MISSING")

    def test_parse_classic_pcap_tcp_and_dns(self) -> None:
        from scapy.all import DNS, DNSQR, Ether, IP, TCP, UDP, wrpcap  # type: ignore

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "sample.pcap"
            pkts = [
                Ether() / IP(src="10.0.0.1", dst="10.0.0.2") / TCP(sport=12345, dport=443, flags="S"),
                Ether() / IP(src="10.0.0.2", dst="10.0.0.1") / TCP(sport=443, dport=12345, flags="SA"),
                Ether() / IP(src="10.0.0.2", dst="10.0.0.1") / TCP(sport=443, dport=12345, flags="R"),
                Ether() / IP(src="10.0.0.1", dst="10.0.0.2") / TCP(sport=12345, dport=443, flags="A"),
                Ether() / IP(src="10.0.0.1", dst="8.8.8.8") / UDP(sport=5000, dport=53) / DNS(qr=0, qd=DNSQR(qname="api.example.com")),
                Ether() / IP(src="8.8.8.8", dst="10.0.0.1") / UDP(sport=53, dport=5000) / DNS(qr=1, rcode=3, qd=DNSQR(qname="api.example.com")),
            ]
            wrpcap(str(p), pkts)
            res = parse_classic_pcap(p)
        self.assertEqual(res.packets_inspected, 6)
        hints = [o.event_hint for o in res.observations]
        self.assertIn("tcp_syn", hints)
        self.assertIn("tcp_syn_ack", hints)
        self.assertIn("tcp_rst", hints)
        self.assertIn("dns_query", hints)
        self.assertIn("dns_nxdomain", hints)

    def test_log_parser_edge_cases(self) -> None:
        with self.assertRaises(LogValidationError):
            validate_log_bytes_header(b"")
        with self.assertRaises(LogValidationError):
            validate_log_bytes_header(b"PK\x03\x04zipdata")
        with self.assertRaises(LogValidationError):
            validate_log_bytes_header(b"\xd4\xc3\xb2\xa1pcapdata")
        with self.assertRaises(LogValidationError):
            validate_log_bytes_header(b"abc\x00def")
        with self.assertRaises(ValueError):
            parse_utc_timestamp("2026-01-01T00:00:00")

        ws = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)
        we = datetime(2026, 1, 1, 10, 10, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            # Invalid UTF-8
            bad_utf = Path(tmp) / "bad.jsonl"
            bad_utf.write_bytes(b"\xff\xfe\xfd\n")
            with self.assertRaises(LogValidationError) as ctx:
                parse_jsonl_file(bad_utf, ws, we)
            self.assertEqual(ctx.exception.error_code, "INVALID_ENCODING")

            # Mixed valid, malformed, blank, non-dict, bad ts, out-of-window, conflicting dup, service mismatch
            mixed = Path(tmp) / "mixed.jsonl"
            lines = [
                "",
                "{not-json",
                "[]",
                json.dumps({"ts": "2026-01-01T10:01:00", "service": "svc", "attempt_id": "a0", "status": 200}),
                json.dumps({"ts": "2026-01-01T10:01:00Z", "service": "svc", "status": 200}),
                json.dumps({"ts": "2026-01-01T10:01:00Z", "service": "svc", "attempt_id": "a-bad-st", "status": 999}),
                json.dumps({"ts": "2026-01-01T10:01:00Z", "service": "svc", "attempt_id": "a-none"}),
                json.dumps({"ts": "2026-01-01T12:00:00Z", "service": "svc", "attempt_id": "a-oow", "status": 200}),
                json.dumps({"ts": "2026-01-01T10:02:00Z", "service": "other", "attempt_id": "a-oth", "status": 200}),
                json.dumps({"ts": "2026-01-01T10:02:00Z", "service": "svc", "attempt_id": "a-conf", "status": 200}),
                json.dumps({"ts": "2026-01-01T10:02:00Z", "service": "svc", "attempt_id": "a-conf", "status": 500}),
                json.dumps({"ts": "2026-01-01T10:02:00Z", "service": "svc", "attempt_id": "a-conf", "status": 429}),
                json.dumps({"ts": "2026-01-01T10:03:00Z", "service": "svc", "attempt_id": "a-dup", "status": 429, "latency_ms": 12.5, "retry_after_s": 5}),
                json.dumps({"ts": "2026-01-01T10:03:00Z", "service": "svc", "attempt_id": "a-dup", "status": 429, "latency_ms": 12.5, "retry_after_s": 5}),
                json.dumps({"ts": "2026-01-01T10:04:00Z", "service": "svc", "attempt_id": "a-ok", "status": 200, "error_code": "TIMEOUT"}),
            ]
            mixed.write_text("\n".join(lines), encoding="utf-8")
            parsed = parse_jsonl_file(mixed, ws, we, expected_service="svc")
        self.assertEqual(parsed.quality.accepted_rows, 2)
        self.assertEqual(parsed.quality.duplicate_rows, 1)
        self.assertEqual(parsed.quality.conflicting_duplicate_rows, 3)
        self.assertEqual(parsed.quality.out_of_window_rows, 1)


class TestMonitoringAndAgentsAndExperiments(unittest.TestCase):
    def test_monitoring_shared_heartbeat_and_disk_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hb = Path(tmp) / ".worker_heartbeat"
            hb.write_text(str(time.time() - 2.0), encoding="utf-8")
            fake_settings = SimpleNamespace(private_storage_dir=tmp)
            with patch("app.routes.monitoring.get_settings", return_value=fake_settings):
                st = monitoring_routes._worker_status(MagicMock())
            self.assertEqual(st["source"], "shared_heartbeat")
            self.assertTrue(st["healthy"])
            self.assertLess(st["heartbeat_age_s"], 10.0)

            # Corrupt heartbeat falls through to queue_state
            hb.write_text("not-a-float", encoding="utf-8")
            mock_db = MagicMock()
            mock_db.scalar.return_value = 2
            with patch("app.routes.monitoring.get_settings", return_value=fake_settings), \
                 patch("app.routes.monitoring.Path") as mock_path_cls:
                # Let real Path work for tmp, fail only /tmp/worker_heartbeat
                real_path = Path
                def _path_factory(arg):
                    p = real_path(arg)
                    if str(arg) == "/tmp/worker_heartbeat":
                        fake_p = MagicMock()
                        fake_p.exists.return_value = False
                        return fake_p
                    return p
                mock_path_cls.side_effect = _path_factory
                st2 = monitoring_routes._worker_status(mock_db)
            self.assertEqual(st2["source"], "queue_state")
            self.assertEqual(st2["running_jobs"], 2)

        with patch("app.routes.monitoring.shutil.disk_usage", side_effect=OSError("stat failed")):
            ds = monitoring_routes._disk_status()
        self.assertFalse(ds["healthy"])
        self.assertEqual(ds["scope"], "unavailable")

    def test_agents_fallback_and_compare_paths(self) -> None:
        fake_settings = SimpleNamespace(
            ollama_base_url="http://localhost:11434",
            ollama_model="llama3.2",
            groq_enabled=True,
            groq_api_key="gsk_test",
            groq_model="openai/gpt-oss-20b",
            ai_timeout_seconds=5,
            ai_provider="auto",
        )
        ok_draft = _valid_draft_json()
        with patch("app.config.get_settings", return_value=fake_settings), \
             patch("app_worker.ai_workflow._call_groq", side_effect=RuntimeError("groq down")), \
             patch("app_worker.ai_workflow._call_ollama", return_value=(ok_draft, TokenUsage(total_tokens=110), 25.0)):
            out = agents_mod.run_multi_agent_workflow(
                case_id="INC-T1",
                service="svc",
                classification="rate_limit",
                is_sample=True,
                verified_builtin_sample=True,
                requested_provider="compare",
                permitted_facts={"attempts": 20, "failures": 15, "failure_rate_pct": 75.0},
                evidence_items=_sample_evidence(),
                retrieved_guides=_sample_guides(),
                rag_source="chromadb",
                rules_finding="rules",
                rules_actions=_sample_actions(),
                rules_limitations=["lim"],
                input_quality_dict={"accepted_rows": 20, "pcap_attached": True, "pcap_packets_inspected": 4},
                ai_enabled=True,
                anomaly_summary_dict={"available": True, "anomaly_count": 2, "severity": "High", "model_version": "iforest-v1.2.0", "patterns": ["error_burst"]},
                historical_comparison_dict={"available": True, "sample_size": 3},
            )
        self.assertEqual(len(out["agent_trace"]), 9)
        self.assertEqual(out["ai_provider"], "ollama")
        self.assertIn("groq_compare_fallback_ollama", out["fallback_reason"])

        # Disabled AI + LangGraph build error fallback
        with patch("app.config.get_settings", return_value=fake_settings), \
             patch("app_worker.agents._build_multi_agent_graph", side_effect=RuntimeError("lg")):
            out2 = agents_mod.run_multi_agent_workflow(
                case_id="INC-T2",
                service="svc",
                classification="healthy",
                is_sample=False,
                verified_builtin_sample=False,
                requested_provider="groq",
                permitted_facts={"attempts": 10, "failures": 0},
                evidence_items=_sample_evidence(),
                retrieved_guides=[],
                rag_source="none",
                rules_finding="all good",
                rules_actions=[],
                rules_limitations=[],
                input_quality_dict={"accepted_rows": 10},
                ai_enabled=False,
            )
        self.assertEqual(out2["mode"], "rules_only")
        self.assertEqual(len(out2["agent_trace"]), 9)
        self.assertEqual(out2["fallback_reason"], "groq_blocked_for_private_data")

    def test_ml_experiments_suite_non_mutating(self) -> None:
        """Runs all 7 controlled Isolation Forest experiments without modifying committed artifacts."""
        with tempfile.TemporaryDirectory() as tmp:
            fake_out = Path(tmp) / "ml_experiments.json"
            with patch.object(exp_mod.Path, "write_text", return_value=1):
                report = exp_mod.run_experiments(promote_if_better=False)
        self.assertEqual(len(report["experiments"]), 7)
        self.assertFalse(report["promoted_iforest_v1_2_0"])
        self.assertIsNotNone(report["winner"])
        self.assertIn("held_out_eval", report["baseline"])


if __name__ == "__main__":
    unittest.main()

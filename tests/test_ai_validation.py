"""Unit tests for LangGraph AI workflow validation, fabricated citation rejection, timeout fallback, and P1 Q&A."""

from __future__ import annotations

import json
import sys
import unittest
from unittest.mock import patch
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "shared", ROOT / "backend", ROOT / "worker"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from tracepilot_shared.schemas import (
    EvidenceItem,
    InputQuality,
    RecommendedAction,
    ReportVersions,
    VerifiedReport,
)
from app_worker.ai_workflow import run_explanation_workflow, validate_ai_draft
from app_worker.qa import answer_case_question


class TestAIValidationAndQA(unittest.TestCase):
    def setUp(self) -> None:
        self.ev = [
            EvidenceItem(ref="E01", kind="aggregate", title="Agg", summary="150 of 200 failed."),
            EvidenceItem(ref="E02", kind="log_line", title="Line 58", summary="a-058 HTTP 429 Retry-After 30s."),
        ]
        self.guides = [
            {"guide_ref": "R01:v1:s2", "runbook_id": "R01", "version": "v1", "section": "2", "heading": "Checks", "text": "Check quota."},
        ]
        self.actions = [
            RecommendedAction(
                code="CHECK_QUOTA",
                title="Check quota",
                summary="Check quota and respect 30s delay.",
                source="R01",
                guide_ref="R01:v1:s2",
                version="v1",
                section="2",
            )
        ]

    def test_valid_ai_draft_accepted(self) -> None:
        raw = json.dumps({
            "classification": "rate_limit",
            "finding": "The service returned HTTP 429 across the burst window.",
            "evidence_ids": ["E01", "E02"],
            "action_codes": ["CHECK_QUOTA"],
            "guide_refs": ["R01:v1:s2"],
            "limitations": ["Exact quota is unknown."],
        })
        draft, err = validate_ai_draft(raw, "rate_limit", {"E01", "E02"}, {"R01:v1:s2"})
        self.assertIsNone(err)
        self.assertIsNotNone(draft)

    def test_fabricated_citation_rejected(self) -> None:
        raw = json.dumps({
            "classification": "rate_limit",
            "finding": "HTTP 429 burst.",
            "evidence_ids": ["E99"],
            "action_codes": ["CHECK_QUOTA"],
            "guide_refs": ["R01:v1:s2"],
            "limitations": [],
        })
        draft, err = validate_ai_draft(raw, "rate_limit", {"E01", "E02"}, {"R01:v1:s2"})
        self.assertIsNone(draft)
        self.assertEqual(err, "fabricated_evidence_ref:E99")

    def test_changed_classification_rejected(self) -> None:
        raw = json.dumps({
            "classification": "upstream_503",
            "finding": "Wrong class.",
            "evidence_ids": ["E01"],
            "action_codes": [],
            "guide_refs": [],
            "limitations": [],
        })
        draft, err = validate_ai_draft(raw, "rate_limit", {"E01"}, {"R01:v1:s2"})
        self.assertIsNone(draft)
        self.assertEqual(err, "classification_mismatch")

    def test_unexpected_field_rejected(self) -> None:
        raw = json.dumps({
            "classification": "rate_limit",
            "finding": "Burst.",
            "evidence_ids": ["E01"],
            "action_codes": [],
            "guide_refs": [],
            "limitations": [],
            "execute_shell": "rm -rf /",
        })
        draft, err = validate_ai_draft(raw, "rate_limit", {"E01"}, {"R01:v1:s2"})
        self.assertIsNone(draft)
        self.assertEqual(err, "schema_validation_failed")

    def test_model_timeout_falls_back_to_rules_only(self) -> None:
        with patch("app_worker.ai_workflow._call_ollama", side_effect=httpx.ReadTimeout("timeout")):
            out = run_explanation_workflow(
                classification="rate_limit",
                is_sample=True,
                permitted_facts={"attempts": 200, "failures": 150},
                evidence_items=self.ev,
                retrieved_guides=self.guides,
                rules_finding="Deterministic finding.",
                rules_actions=self.actions,
                rules_limitations=["Exact quota unknown."],
                ai_enabled=True,
                ai_provider="ollama",
                ai_model="llama3.2",
            )
        self.assertEqual(out["mode"], "rules_only")
        self.assertEqual(out["fallback_reason"], "model_timeout")
        self.assertEqual(out["finding"], "Deterministic finding.")

    def test_groq_failure_falls_back_to_ollama(self) -> None:
        from tracepilot_shared.schemas import TokenUsage
        ollama_json = json.dumps({
            "classification": "rate_limit",
            "finding": "Ollama fallback confirmed HTTP 429.",
            "root_cause_explanation": "Requests hit rate limiting as shown in E01 and E02.",
            "evidence_ids": ["E01", "E02"],
            "action_codes": ["CHECK_QUOTA"],
            "guide_refs": ["R01:v1:s2"],
            "limitations": ["Exact quota unknown."],
        })
        with patch("app_worker.ai_workflow._call_groq", side_effect=httpx.ReadTimeout("groq timeout")), \
             patch("app_worker.ai_workflow._call_ollama", return_value=(ollama_json, TokenUsage(prompt_tokens=100, completion_tokens=50, total_tokens=150), 250.0)):
            out = run_explanation_workflow(
                classification="rate_limit",
                is_sample=True,
                permitted_facts={"attempts": 200, "failures": 150},
                evidence_items=self.ev,
                retrieved_guides=self.guides,
                rules_finding="Deterministic finding.",
                rules_actions=self.actions,
                rules_limitations=["Exact quota unknown."],
                ai_enabled=True,
                ai_provider="groq",
            )
        self.assertEqual(out["mode"], "assisted")
        self.assertEqual(out["ai_provider"], "ollama")
        self.assertIn("fallback_ollama", out["fallback_reason"] or "")

    def test_private_upload_never_calls_groq(self) -> None:
        from tracepilot_shared.schemas import TokenUsage
        ollama_json = json.dumps({
            "classification": "rate_limit",
            "finding": "Local Ollama only.",
            "root_cause_explanation": "Kept locally per privacy policy.",
            "evidence_ids": ["E01"],
            "action_codes": ["CHECK_QUOTA"],
            "guide_refs": ["R01:v1:s2"],
            "limitations": [],
        })
        with patch("app_worker.ai_workflow._call_groq") as mock_groq, \
             patch("app_worker.ai_workflow._call_ollama", return_value=(ollama_json, TokenUsage(prompt_tokens=80, completion_tokens=40, total_tokens=120), 180.0)):
            out = run_explanation_workflow(
                classification="rate_limit",
                is_sample=False,
                permitted_facts={"attempts": 10, "failures": 8},
                evidence_items=self.ev,
                retrieved_guides=self.guides,
                rules_finding="Deterministic finding.",
                rules_actions=self.actions,
                rules_limitations=[],
                ai_enabled=True,
                ai_provider="groq",
            )
            mock_groq.assert_not_called()
        self.assertEqual(out["ai_provider"], "ollama")
        self.assertEqual(out["fallback_reason"], "groq_blocked_for_private_data")

    def test_p1_qa_in_scope_and_out_of_scope(self) -> None:
        rep = VerifiedReport(
            case_id="INC-042",
            service="support-bot",
            is_sample=True,
            sample_id="INC-042",
            window_start="2026-12-28T10:00:00Z",
            window_end="2026-12-28T10:05:00Z",
            classification="rate_limit",
            classification_label="Rate Limiting (HTTP 429)",
            mode="rules_only",
            attempts=200,
            failures=150,
            successes=50,
            failure_rate_pct=75.0,
            first_affected_minute="10:01",
            finding="HTTP 429 burst.",
            evidence=self.ev,
            actions=self.actions,
            limitations=["Exact quota unknown."],
            input_quality=InputQuality(total_lines=200, accepted_rows=200),
            versions=ReportVersions(rules_version="v1", prompt_version="v1", index_version="v1", runbook_version="v1"),
            created_at="2026-12-28T10:06:00Z",
        )
        ok_res = answer_case_question(rep, "Why was this classified as throttling?", requested_provider="disabled")
        self.assertTrue(ok_res.in_scope)
        self.assertIn("E01", ok_res.cited_evidence_ids)

        oos_res = answer_case_question(rep, "What is the weather in Tokyo today?", requested_provider="disabled")
        self.assertFalse(oos_res.in_scope)
        self.assertIsNotNone(oos_res.scope_warning)


if __name__ == "__main__":
    unittest.main()

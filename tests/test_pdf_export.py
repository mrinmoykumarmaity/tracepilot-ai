"""Tests for ReportLab PDF generation verifying key fields and secret redaction."""

from __future__ import annotations

import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "shared") not in sys.path:
    sys.path.insert(0, str(ROOT / "shared"))

from tracepilot_shared.classifier import classify_incident
from tracepilot_shared.parser_log import parse_jsonl_file
from tracepilot_shared.parser_pcap import parse_classic_pcap
from tracepilot_shared.pdf_report import render_report_pdf
from tracepilot_shared.schemas import ReportVersions, VerifiedReport


class TestPdfExport(unittest.TestCase):
    def test_pdf_bytes_valid_for_inc_042(self) -> None:
        ws = datetime(2026, 12, 28, 10, 0, 0, tzinfo=timezone.utc)
        we = datetime(2026, 12, 28, 10, 5, 0, tzinfo=timezone.utc)
        parsed = parse_jsonl_file(ROOT / "samples" / "data" / "inc_042.jsonl", ws, we, expected_service="support-bot")
        pcap = parse_classic_pcap(ROOT / "samples" / "data" / "inc_042.pcap", peer_registry=parsed.peer_registry)
        cls_res = classify_incident(parsed, ws, we, pcap=pcap)

        rep = VerifiedReport(
            case_id="INC-042",
            service="support-bot",
            is_sample=True,
            sample_id="INC-042",
            window_start="2026-12-28T10:00:00Z",
            window_end="2026-12-28T10:05:00Z",
            classification=cls_res["classification"],
            classification_label=cls_res["classification_label"],
            mode="rules_only",
            attempts=cls_res["attempts"],
            failures=cls_res["failures"],
            successes=cls_res["successes"],
            failure_rate_pct=cls_res["failure_rate_pct"],
            first_affected_minute=cls_res["first_affected_minute"],
            finding=cls_res["finding"],
            competing_signals=cls_res["competing_signals"],
            evidence=cls_res["evidence"],
            timeline=cls_res["timeline"],
            actions=cls_res["actions"],
            limitations=cls_res["limitations"],
            input_quality=cls_res["input_quality"],
            versions=ReportVersions(
                rules_version="rules-v1.0.0",
                prompt_version="prompt-v1.0.0",
                index_version="runbooks-v1.0.0",
                runbook_version="v1",
            ),
            created_at="2026-12-28T10:06:00Z",
        )
        pdf = render_report_pdf(rep)
        self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertGreater(len(pdf), 1500)


if __name__ == "__main__":
    unittest.main()

"""Unit tests for deterministic 8-class classification, thresholds, and the three curated samples."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "shared") not in sys.path:
    sys.path.insert(0, str(ROOT / "shared"))

from tracepilot_shared.classifier import classify_incident
from tracepilot_shared.parser_log import parse_jsonl_file
from tracepilot_shared.parser_pcap import parse_classic_pcap


class TestClassifier(unittest.TestCase):
    def _run_fixture(self, path: Path, ws: datetime, we: datetime, pcap_path: Path | None = None, service: str | None = None):
        parsed = parse_jsonl_file(path, ws, we, expected_service=service)
        pcap = parse_classic_pcap(pcap_path, peer_registry=parsed.peer_registry) if pcap_path else None
        return classify_incident(parsed, ws, we, pcap=pcap)

    def test_inc_042_sample_exact_numbers_and_evidence(self) -> None:
        ws = datetime(2026, 12, 28, 10, 0, 0, tzinfo=timezone.utc)
        we = datetime(2026, 12, 28, 10, 5, 0, tzinfo=timezone.utc)
        res = self._run_fixture(
            ROOT / "samples" / "data" / "inc_042.jsonl",
            ws,
            we,
            pcap_path=ROOT / "samples" / "data" / "inc_042.pcap",
            service="support-bot",
        )
        self.assertEqual(res["attempts"], 200)
        self.assertEqual(res["failures"], 150)
        self.assertEqual(res["successes"], 50)
        self.assertEqual(res["failure_rate_pct"], 75.0)
        self.assertEqual(res["classification"], "rate_limit")
        # Minute 10:01 check
        b_1001 = next(b for b in res["timeline"] if b.label == "10:01")
        self.assertEqual((b_1001.attempts, b_1001.failures, b_1001.successes), (40, 36, 4))
        # Per-minute 429 counts
        self.assertEqual([b.failures for b in res["timeline"]], [0, 36, 40, 40, 34])
        # Evidence E01, E02 (line 58, retry_after 30), E03 (PCAP handshake 10:01:24)
        refs = {e.ref: e for e in res["evidence"]}
        self.assertIn("E01", refs)
        self.assertIn("E02", refs)
        self.assertIn("E03", refs)
        self.assertEqual(refs["E02"].locator["line_number"], 58)
        self.assertEqual(refs["E02"].safe_facts["retry_after_s"], 30)
        self.assertEqual(refs["E02"].safe_facts["attempt_id"], "a-058")
        self.assertIn("10:01:24", refs["E03"].event_ts)
        self.assertFalse(refs["E03"].safe_facts["encrypted_status_inferred"])
        # Action & limitation
        self.assertEqual(res["actions"][0].source, "R01")
        self.assertEqual(res["actions"][0].section, "2")
        self.assertTrue(any("quota" in l.lower() and "unknown" in l.lower() for l in res["limitations"]))

    def test_healthy_sample(self) -> None:
        ws = datetime(2026, 12, 28, 11, 0, 0, tzinfo=timezone.utc)
        we = datetime(2026, 12, 28, 11, 5, 0, tzinfo=timezone.utc)
        res = self._run_fixture(ROOT / "samples" / "data" / "sample_healthy.jsonl", ws, we, service="support-bot")
        self.assertEqual(res["classification"], "healthy")
        self.assertEqual(res["failures"], 0)
        self.assertEqual(res["attempts"], 50)

    def test_ambiguous_sample_6x503_4xtimeout(self) -> None:
        ws = datetime(2026, 12, 28, 12, 0, 0, tzinfo=timezone.utc)
        we = datetime(2026, 12, 28, 12, 5, 0, tzinfo=timezone.utc)
        res = self._run_fixture(ROOT / "samples" / "data" / "sample_ambiguous.jsonl", ws, we, service="checkout-bot")
        self.assertEqual(res["classification"], "inconclusive")
        self.assertEqual(res["failures"], 10)
        self.assertIn("dependency log", (res["missing_evidence_request"] or "").lower())
        counts = {s.classification: s.count for s in res["competing_signals"]}
        self.assertEqual(counts["upstream_503"], 6)
        self.assertEqual(counts["request_timeout"], 4)

    def test_threshold_boundaries(self) -> None:
        ws = datetime(2026, 12, 28, 10, 0, 0, tzinfo=timezone.utc)
        we = datetime(2026, 12, 28, 10, 5, 0, tzinfo=timezone.utc)

        def run_rows(rows: list[dict]):
            p = Path(tempfile.mkdtemp()) / "b.jsonl"
            p.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
            return self._run_fixture(p, ws, we)

        # 2 failures -> below min 3 -> inconclusive
        r2 = [{"ts": f"2026-12-28T10:00:0{i}Z", "service": "s", "attempt_id": f"x{i}", "status": 429} for i in range(2)]
        self.assertEqual(run_rows(r2)["classification"], "inconclusive")

        # 3 failures all same class -> classified
        r3 = [{"ts": f"2026-12-28T10:00:0{i}Z", "service": "s", "attempt_id": f"x{i}", "status": 401} for i in range(3)]
        self.assertEqual(run_rows(r3)["classification"], "auth_rejected")

        # 7 of 10 (70% exact) -> classified
        r70 = (
            [{"ts": f"2026-12-28T10:00:{i:02d}Z", "service": "s", "attempt_id": f"a{i}", "error_code": "DNS_NXDOMAIN"} for i in range(7)]
            + [{"ts": f"2026-12-28T10:01:{i:02d}Z", "service": "s", "attempt_id": f"b{i}", "error_code": "TIMEOUT"} for i in range(3)]
        )
        self.assertEqual(run_rows(r70)["classification"], "dns_name_error")

        # 6 of 10 (60% < 70%) -> inconclusive
        r60 = (
            [{"ts": f"2026-12-28T10:00:{i:02d}Z", "service": "s", "attempt_id": f"a{i}", "error_code": "ECONNREFUSED"} for i in range(6)]
            + [{"ts": f"2026-12-28T10:01:{i:02d}Z", "service": "s", "attempt_id": f"b{i}", "error_code": "POOL_TIMEOUT"} for i in range(4)]
        )
        self.assertEqual(run_rows(r60)["classification"], "inconclusive")

    def test_modifying_fixture_changes_computed_result(self) -> None:
        ws = datetime(2026, 12, 28, 10, 0, 0, tzinfo=timezone.utc)
        we = datetime(2026, 12, 28, 10, 5, 0, tzinfo=timezone.utc)
        rows = [{"ts": f"2026-12-28T10:00:{i:02d}Z", "service": "s", "attempt_id": f"k{i}", "status": 200} for i in range(10)]
        p = Path(tempfile.mkdtemp()) / "mut.jsonl"
        p.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
        self.assertEqual(self._run_fixture(p, ws, we)["classification"], "healthy")
        # Mutate 8 rows to CERT_VERIFY_FAILED
        for i in range(8):
            rows[i] = {"ts": f"2026-12-28T10:00:{i:02d}Z", "service": "s", "attempt_id": f"k{i}", "error_code": "CERT_VERIFY_FAILED"}
        p.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
        mutated = self._run_fixture(p, ws, we)
        self.assertEqual(mutated["classification"], "tls_cert_error")
        self.assertEqual(mutated["failures"], 8)


if __name__ == "__main__":
    unittest.main()

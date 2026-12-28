"""Unit tests for JSONL parsing, UTC normalization, deduplication, conflict exclusion, and redaction."""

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

from tracepilot_shared.parser_log import LogValidationError, parse_jsonl_file, validate_log_bytes_header
from tracepilot_shared.redaction import redact_text, sanitize_path


class TestParserAndRedaction(unittest.TestCase):
    def setUp(self) -> None:
        self.ws = datetime(2026, 12, 28, 10, 0, 0, tzinfo=timezone.utc)
        self.we = datetime(2026, 12, 28, 10, 5, 0, tzinfo=timezone.utc)

    def _write_temp(self, lines: list[str]) -> Path:
        td = tempfile.mkdtemp()
        p = Path(td) / "test.jsonl"
        p.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return p

    def test_98_valid_and_2_malformed_lines(self) -> None:
        lines = []
        for i in range(98):
            lines.append(json.dumps({
                "ts": f"2026-12-28T10:01:{i % 59:02d}Z",
                "service": "support-bot",
                "attempt_id": f"v-{i:03d}",
                "status": 200,
                "latency_ms": 120,
            }))
        # Insert 2 malformed lines at line 10 and line 50
        lines.insert(9, "{not-valid-json")
        lines.insert(49, json.dumps({"ts": "2026-12-28T10:01:10", "service": "support-bot", "attempt_id": "bad-tz", "status": 200}))
        p = self._write_temp(lines)
        res = parse_jsonl_file(p, self.ws, self.we, expected_service="support-bot")
        self.assertEqual(res.quality.accepted_rows, 98)
        self.assertEqual(res.quality.skipped_lines, 2)
        skipped_nums = [s.line_number for s in res.quality.skipped_samples]
        self.assertIn(10, skipped_nums)
        self.assertIn(50, skipped_nums)

    def test_duplicate_and_conflicting_duplicate_handling(self) -> None:
        dup_row = {"ts": "2026-12-28T10:01:10Z", "service": "svc", "attempt_id": "a-1", "status": 429}
        conflict_a = {"ts": "2026-12-28T10:01:11Z", "service": "svc", "attempt_id": "a-2", "status": 200}
        conflict_b = {"ts": "2026-12-28T10:01:11Z", "service": "svc", "attempt_id": "a-2", "status": 503}
        unique_ok = {"ts": "2026-12-28T10:01:12Z", "service": "svc", "attempt_id": "a-3", "status": 200}
        p = self._write_temp([json.dumps(r) for r in (dup_row, dup_row, conflict_a, conflict_b, unique_ok)])
        res = parse_jsonl_file(p, self.ws, self.we)
        # a-1 deduplicated to 1, a-2 excluded completely (both rows), a-3 kept => 2 accepted
        self.assertEqual(res.quality.accepted_rows, 2)
        self.assertEqual(res.quality.duplicate_rows, 1)
        self.assertEqual(res.quality.conflicting_duplicate_rows, 2)
        self.assertEqual({a.attempt_id for a in res.attempts}, {"a-1", "a-3"})

    def test_window_is_start_inclusive_end_exclusive(self) -> None:
        rows = [
            {"ts": "2026-12-28T10:00:00Z", "service": "svc", "attempt_id": "in-start", "status": 200},
            {"ts": "2026-12-28T10:05:00Z", "service": "svc", "attempt_id": "out-end", "status": 200},
        ]
        p = self._write_temp([json.dumps(r) for r in rows])
        res = parse_jsonl_file(p, self.ws, self.we)
        self.assertEqual([a.attempt_id for a in res.attempts], ["in-start"])
        self.assertEqual(res.quality.out_of_window_rows, 1)

    def test_timezone_offset_converted_to_utc(self) -> None:
        # 15:31:00+05:30 == 10:01:00Z
        p = self._write_temp([json.dumps({
            "ts": "2026-12-28T15:31:00+05:30",
            "service": "svc",
            "attempt_id": "ist-1",
            "status": 200,
        })])
        res = parse_jsonl_file(p, self.ws, self.we)
        self.assertEqual(res.attempts[0].ts.strftime("%Y-%m-%dT%H:%M:%SZ"), "2026-12-28T10:01:00Z")

    def test_no_valid_rows_fails_clearly(self) -> None:
        p = self._write_temp(["not json", "{}"])
        with self.assertRaises(LogValidationError) as ctx:
            parse_jsonl_file(p, self.ws, self.we)
        self.assertEqual(ctx.exception.error_code, "NO_VALID_IN_WINDOW_ROWS")

    def test_reject_archive_and_pcapng_as_log(self) -> None:
        with self.assertRaises(LogValidationError) as ctx:
            validate_log_bytes_header(b"PK\x03\x04fakezip")
        self.assertEqual(ctx.exception.error_code, "ARCHIVE_REJECTED")
        with self.assertRaises(LogValidationError) as ctx2:
            validate_log_bytes_header(b"\x0a\x0d\x0d\x0apcapng")
        self.assertEqual(ctx2.exception.error_code, "WRONG_FILE_TYPE")

    def test_secret_and_query_redaction(self) -> None:
        dirty = "Authorization: Bearer supersecretTOKEN123 api_key=sk-1234567890abcdef user@example.com 10.20.30.40 ?token=abc"
        cleaned = redact_text(dirty)
        self.assertNotIn("supersecretTOKEN123", cleaned)
        self.assertNotIn("sk-1234567890abcdef", cleaned)
        self.assertNotIn("user@example.com", cleaned)
        self.assertNotIn("10.20.30.40", cleaned)
        self.assertNotIn("token=abc", cleaned)

        clean_path = sanitize_path("/v1/chat?api_key=secret123&foo=bar")
        self.assertEqual(clean_path, "/v1/chat")


if __name__ == "__main__":
    unittest.main()

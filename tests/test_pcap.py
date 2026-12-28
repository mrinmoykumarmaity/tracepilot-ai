"""Unit tests for offline classic PCAP header validation and Scapy metadata parsing."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "shared") not in sys.path:
    sys.path.insert(0, str(ROOT / "shared"))

from tracepilot_shared.parser_pcap import PcapValidationError, parse_classic_pcap, validate_pcap_header


class TestPcapParser(unittest.TestCase):
    def test_valid_inc_042_classic_pcap(self) -> None:
        pcap_path = ROOT / "samples" / "data" / "inc_042.pcap"
        res = parse_classic_pcap(pcap_path)
        self.assertGreaterEqual(res.packets_inspected, 3)
        hints = [o.event_hint for o in res.observations]
        self.assertIn("tcp_syn", hints)
        self.assertIn("tcp_syn_ack", hints)

    def test_reject_pcapng_and_archives_and_truncated(self) -> None:
        with self.assertRaises(PcapValidationError) as ctx:
            validate_pcap_header(b"\x0a\x0d\x0d\x0a" + b"\x00" * 20)
        self.assertEqual(ctx.exception.error_code, "PCAPNG_REJECTED")

        with self.assertRaises(PcapValidationError) as ctx2:
            validate_pcap_header(b"PK\x03\x04" + b"\x00" * 20)
        self.assertEqual(ctx2.exception.error_code, "ARCHIVE_REJECTED")

        with self.assertRaises(PcapValidationError) as ctx3:
            validate_pcap_header(b"\x00\x01")
        self.assertEqual(ctx3.exception.error_code, "PCAP_TRUNCATED")

    def test_invalid_binary_rejected(self) -> None:
        p = Path(tempfile.mkdtemp()) / "bad.pcap"
        p.write_bytes(b"NOT_A_PCAP_FILE_AT_ALL")
        with self.assertRaises(PcapValidationError) as ctx:
            parse_classic_pcap(p)
        self.assertEqual(ctx.exception.error_code, "INVALID_PCAP")


if __name__ == "__main__":
    unittest.main()

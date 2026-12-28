"""Deterministic generator for TracePilot curated sample incidents.

Generates real JSONL application logs and a matching synthetic classic .pcap file.
The worker processes these files through the exact same pipeline as private uploads.
"""

from __future__ import annotations

import json
import struct
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"


def _write_jsonl(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        for rec in records:
            fh.write(json.dumps(rec, separators=(",", ":")) + "\n")


def _build_synthetic_classic_pcap(path: Path, handshake_epoch_s: float) -> None:
    """Write a minimal valid classic PCAP (little-endian microsecond) with a synthetic TCP 3-way handshake.

    Uses pure Python struct encoding (Ethernet + IPv4 + TCP) with RFC 5737 TEST-NET addresses
    so it runs with zero external dependencies and contains no application payload.
    """
    path.parent.mkdir(parents=True, exist_ok=True)

    def _eth_ipv4_tcp(src_ip: str, dst_ip: str, sport: int, dport: int, seq: int, ack: int, flags: int) -> bytes:
        eth = b"\x02\x00\x00\x00\x00\x02\x02\x00\x00\x00\x00\x01\x08\x00"
        src_b = bytes(int(p) for p in src_ip.split("."))
        dst_b = bytes(int(p) for p in dst_ip.split("."))
        tcp_hdr = struct.pack("!HHIIBBHHH", sport, dport, seq, ack, 0x50, flags, 64240, 0, 0)
        total_len = 20 + len(tcp_hdr)
        ip_hdr = struct.pack("!BBHHHBBH4s4s", 0x45, 0, total_len, 1, 0, 64, 6, 0, src_b, dst_b)
        return eth + ip_hdr + tcp_hdr

    # PCAP global header: magic, v2.4, tz=0, sigfigs=0, snaplen=65535, linktype=1 (Ethernet)
    global_hdr = struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1)

    packets = [
        # Synthetic TCP 3-way handshake at 2026-12-28T10:01:24Z (1s before attempt a-058)
        (handshake_epoch_s, _eth_ipv4_tcp("192.0.2.10", "198.51.100.20", 51420, 443, 1000, 0, 0x02)),          # SYN
        (handshake_epoch_s + 0.02, _eth_ipv4_tcp("198.51.100.20", "192.0.2.10", 443, 51420, 2000, 1001, 0x12)), # SYN-ACK
        (handshake_epoch_s + 0.04, _eth_ipv4_tcp("192.0.2.10", "198.51.100.20", 51420, 443, 1001, 2001, 0x10)), # ACK
        # Additional background connection outside retry_after line for realism
        (handshake_epoch_s - 45.0, _eth_ipv4_tcp("192.0.2.10", "198.51.100.20", 51400, 443, 500, 0, 0x02)),
    ]

    with path.open("wb") as fh:
        fh.write(global_hdr)
        for ts, frame in packets:
            sec = int(ts)
            usec = int(round((ts - sec) * 1_000_000))
            pkt_hdr = struct.pack("<IIII", sec, usec, len(frame), len(frame))
            fh.write(pkt_hdr)
            fh.write(frame)


def generate_inc_042() -> None:
    """INC-042: support-bot, 2026-12-28 10:00..10:05 UTC (end exclusive).

    40 unique attempts/min = 200 total.
    HTTP 429 counts per minute: [0, 36, 40, 40, 34] => 150 HTTP 429, 50 HTTP 200.
    Line 58 (1-indexed): a-058 at 10:01:25Z, status 429, latency_ms 182, retry_after_s 30, peer api.example.
    """
    start = datetime(2026, 12, 28, 10, 0, 0, tzinfo=timezone.utc)
    fail_counts = [0, 36, 40, 40, 34]
    records: list[dict] = []
    attempt_idx = 0

    for minute_offset, n_429 in enumerate(fail_counts):
        n_200 = 40 - n_429
        for pos in range(40):
            attempt_idx += 1
            line_num = attempt_idx
            # Put successes at the start of the minute so line 58 (pos=17 in min 1) is HTTP 429
            is_429 = pos >= n_200
            # Spread timestamps deterministically across [0, 59] seconds; pin line 58 to 10:01:25Z
            sec = int((pos / 40.0) * 58)
            if line_num == 58:
                sec = 25
            ts = start + timedelta(minutes=minute_offset, seconds=sec)
            ts_str = ts.strftime("%Y-%m-%dT%H:%M:%SZ")

            if line_num == 58:
                rec = {
                    "ts": ts_str,
                    "service": "support-bot",
                    "attempt_id": "a-058",
                    "status": 429,
                    "latency_ms": 182,
                    "retry_after_s": 30,
                    "peer": "api.example",
                    "method": "POST",
                    "path": "/v1/chat/completions",
                }
            elif is_429:
                rec = {
                    "ts": ts_str,
                    "service": "support-bot",
                    "attempt_id": f"a-{attempt_idx:03d}",
                    "status": 429,
                    "latency_ms": 140 + (attempt_idx % 95),
                    "retry_after_s": 30,
                    "peer": "api.example",
                    "method": "POST",
                    "path": "/v1/chat/completions",
                }
            else:
                rec = {
                    "ts": ts_str,
                    "service": "support-bot",
                    "attempt_id": f"a-{attempt_idx:03d}",
                    "status": 200,
                    "latency_ms": 210 + (attempt_idx % 120),
                    "peer": "api.example",
                    "method": "POST",
                    "path": "/v1/chat/completions",
                }
            records.append(rec)

    assert len(records) == 200
    assert records[57]["attempt_id"] == "a-058"
    assert records[57]["ts"] == "2026-12-28T10:01:25Z"
    assert records[57]["status"] == 429
    assert records[57]["latency_ms"] == 182
    assert records[57]["retry_after_s"] == 30
    assert records[57]["peer"] == "api.example"

    _write_jsonl(DATA_DIR / "inc_042.jsonl", records)
    handshake_ts = datetime(2026, 12, 28, 10, 1, 24, tzinfo=timezone.utc).timestamp()
    _build_synthetic_classic_pcap(DATA_DIR / "inc_042.pcap", handshake_ts)


def generate_healthy_sample() -> None:
    """Healthy sample: 50 unique attempts over 5 minutes, all HTTP 200."""
    start = datetime(2026, 12, 28, 11, 0, 0, tzinfo=timezone.utc)
    records: list[dict] = []
    idx = 0
    for minute_offset in range(5):
        for pos in range(10):
            idx += 1
            ts = start + timedelta(minutes=minute_offset, seconds=pos * 5)
            records.append({
                "ts": ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "service": "support-bot",
                "attempt_id": f"h-{idx:03d}",
                "status": 200,
                "latency_ms": 185 + (idx % 45),
                "peer": "api.example",
                "method": "POST",
                "path": "/v1/chat/completions",
            })
    _write_jsonl(DATA_DIR / "sample_healthy.jsonl", records)


def generate_ambiguous_sample() -> None:
    """Ambiguous sample: 6 upstream HTTP 503 responses + 4 TIMEOUT errors (60% < 70% -> inconclusive)."""
    start = datetime(2026, 12, 28, 12, 0, 0, tzinfo=timezone.utc)
    records: list[dict] = []
    # 6 HTTP 503 from dependency billing-api
    for i in range(6):
        ts = start + timedelta(minutes=i // 2, seconds=(i % 2) * 20 + 5)
        records.append({
            "ts": ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "service": "checkout-bot",
            "attempt_id": f"m-{i + 1:03d}",
            "status": 503,
            "dependency": "billing-api",
            "latency_ms": 310 + i * 15,
            "peer": "billing.internal",
            "method": "POST",
            "path": "/v1/invoices",
        })
    # 4 TIMEOUT errors
    for j in range(4):
        idx = 6 + j + 1
        ts = start + timedelta(minutes=2 + (j // 2), seconds=(j % 2) * 25 + 8)
        records.append({
            "ts": ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "service": "checkout-bot",
            "attempt_id": f"m-{idx:03d}",
            "error_code": "TIMEOUT",
            "dependency": "billing-api",
            "latency_ms": 5000 + j * 120,
            "peer": "billing.internal",
            "method": "POST",
            "path": "/v1/invoices",
        })
    _write_jsonl(DATA_DIR / "sample_ambiguous.jsonl", records)


def generate_server_503_sample() -> None:
    """Synthetic server-error incident: 42 HTTP 503 + 8 HTTP 200 (84% -> upstream_503)."""
    start = datetime(2026, 12, 28, 13, 0, 0, tzinfo=timezone.utc)
    records: list[dict] = []
    idx = 0
    for m in range(5):
        for pos in range(10):
            idx += 1
            is_fail = idx > 8
            records.append({
                "ts": (start + timedelta(minutes=m, seconds=pos * 5)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "service": "payment-gateway",
                "attempt_id": f"s503-{idx:03d}",
                "status": 503 if is_fail else 200,
                "dependency": "ledger-service",
                "latency_ms": (680 + (idx % 190)) if is_fail else (140 + (idx % 30)),
                "peer": "ledger.internal",
                "method": "POST",
                "path": "/v1/charges",
            })
    _write_jsonl(DATA_DIR / "sample_server_503.jsonl", records)


def generate_auth_401_sample() -> None:
    """Synthetic auth rejection incident: 34 HTTP 401 + 6 HTTP 200 (85% -> auth_rejected)."""
    start = datetime(2026, 12, 28, 14, 0, 0, tzinfo=timezone.utc)
    records: list[dict] = []
    idx = 0
    for m in range(4):
        for pos in range(10):
            idx += 1
            is_fail = idx > 6
            records.append({
                "ts": (start + timedelta(minutes=m, seconds=pos * 5)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "service": "auth-proxy",
                "attempt_id": f"s401-{idx:03d}",
                "status": 401 if is_fail else 200,
                "latency_ms": 48 + (idx % 20),
                "peer": "idp.internal",
                "method": "GET",
                "path": "/v1/session/verify",
            })
    _write_jsonl(DATA_DIR / "sample_auth_401.jsonl", records)


def generate_dns_sample() -> None:
    """Synthetic DNS failure incident: 32 DNS_NXDOMAIN + 8 HTTP 200 (80% -> dns_name_error)."""
    start = datetime(2026, 12, 28, 15, 0, 0, tzinfo=timezone.utc)
    records: list[dict] = []
    idx = 0
    for m in range(4):
        for pos in range(10):
            idx += 1
            is_fail = idx > 8
            rec: dict = {
                "ts": (start + timedelta(minutes=m, seconds=pos * 5)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "service": "search-api",
                "attempt_id": f"sdns-{idx:03d}",
                "latency_ms": (90 + (idx % 35)) if is_fail else (120 + (idx % 30)),
                "peer": "search-index.internal",
                "method": "POST",
                "path": "/v1/query",
            }
            if is_fail:
                rec["error_code"] = "DNS_NXDOMAIN"
            else:
                rec["status"] = 200
            records.append(rec)
    _write_jsonl(DATA_DIR / "sample_dns_nxdomain.jsonl", records)


def generate_timeout_sample() -> None:
    """Synthetic high-latency / timeout incident: 32 TIMEOUT (4.5-6.5s) + 8 HTTP 200 (80% -> request_timeout)."""
    start = datetime(2026, 12, 28, 16, 0, 0, tzinfo=timezone.utc)
    records: list[dict] = []
    idx = 0
    for m in range(4):
        for pos in range(10):
            idx += 1
            is_fail = idx > 8
            rec: dict = {
                "ts": (start + timedelta(minutes=m, seconds=pos * 5)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "service": "checkout-bot",
                "attempt_id": f"sto-{idx:03d}",
                "latency_ms": (4600 + (idx % 18) * 105) if is_fail else (220 + (idx % 45)),
                "peer": "shipping.internal",
                "method": "POST",
                "path": "/v1/quotes",
            }
            if is_fail:
                rec["error_code"] = "TIMEOUT"
            else:
                rec["status"] = 200
            records.append(rec)
    _write_jsonl(DATA_DIR / "sample_timeout.jsonl", records)


def generate_all() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    generate_inc_042()
    generate_healthy_sample()
    generate_ambiguous_sample()
    generate_server_503_sample()
    generate_auth_401_sample()
    generate_dns_sample()
    generate_timeout_sample()
    print(f"Generated synthetic samples in {DATA_DIR}")


if __name__ == "__main__":
    generate_all()

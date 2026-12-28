"""Offline classic PCAP metadata parser using Scapy (no payloads retained, no network access)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .constants import ARCHIVE_MAGICS, LIMITS, PCAPNG_MAGIC, PCAP_CLASSIC_MAGICS
from .redaction import PeerAliasRegistry


class PcapValidationError(ValueError):
    def __init__(self, error_code: str, message: str) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.message = message


@dataclass
class PcapObservation:
    packet_number: int
    ts: datetime
    src_alias: Optional[str]
    dst_alias: Optional[str]
    dst_port: Optional[int]
    protocol: str
    tcp_flags: Optional[str] = None
    event_hint: Optional[str] = None  # e.g. "tcp_syn", "tcp_syn_ack", "tcp_handshake", "tcp_rst", "dns_nxdomain", "tls_client_hello"
    host_hint_alias: Optional[str] = None


@dataclass
class ParsedPcapResult:
    observations: list[PcapObservation]
    packets_inspected: int
    packets_retained: int
    notes: list[str]


def validate_pcap_header(data: bytes) -> None:
    if len(data) < 4:
        raise PcapValidationError("PCAP_TRUNCATED", "Packet capture file is too short or truncated.")
    for magic in ARCHIVE_MAGICS:
        if data.startswith(magic):
            raise PcapValidationError("ARCHIVE_REJECTED", "Archive files are not supported. Upload a classic .pcap file.")
    if data.startswith(PCAPNG_MAGIC):
        raise PcapValidationError("PCAPNG_REJECTED", "PCAPNG files are not supported in v1. Export as classic .pcap.")
    if not any(data.startswith(m) for m in PCAP_CLASSIC_MAGICS):
        raise PcapValidationError("INVALID_PCAP", "File does not have a valid classic .pcap header.")


def parse_classic_pcap(
    file_path: Path,
    peer_registry: Optional[PeerAliasRegistry] = None,
) -> ParsedPcapResult:
    """Extract metadata-only observations from a classic .pcap file. Never retains payloads or establishes HTTP status."""
    if not file_path.exists():
        raise PcapValidationError("PCAP_MISSING", "Packet capture file was not found.")

    size = file_path.stat().st_size
    if size > LIMITS["MAX_PCAP_BYTES"]:
        raise PcapValidationError("PCAP_TOO_LARGE", "Packet capture exceeds the 25 MiB limit.")

    with file_path.open("rb") as fh:
        header = fh.read(24)
    validate_pcap_header(header)

    try:
        from scapy.all import DNS, IP, IPv6, PcapReader, TCP, UDP  # type: ignore
    except ImportError as exc:
        raise PcapValidationError(
            "SCAPY_UNAVAILABLE",
            "Scapy is not installed in this environment; packet metadata parsing is unavailable.",
        ) from exc

    registry = peer_registry or PeerAliasRegistry()
    observations: list[PcapObservation] = []
    packets_inspected = 0
    notes: list[str] = []

    try:
        with PcapReader(str(file_path)) as reader:
            for pkt_idx, pkt in enumerate(reader, start=1):
                if pkt_idx > LIMITS["MAX_PCAP_PACKETS"]:
                    raise PcapValidationError(
                        "TOO_MANY_PACKETS",
                        f"Packet capture exceeds the {LIMITS['MAX_PCAP_PACKETS']:,} packet limit.",
                    )
                packets_inspected += 1
                ts = datetime.fromtimestamp(float(pkt.time), tz=timezone.utc)

                src_ip: Optional[str] = None
                dst_ip: Optional[str] = None
                if pkt.haslayer(IP):
                    src_ip = pkt[IP].src
                    dst_ip = pkt[IP].dst
                elif pkt.haslayer(IPv6):
                    src_ip = pkt[IPv6].src
                    dst_ip = pkt[IPv6].dst

                src_alias = registry.alias(src_ip) if src_ip else None
                dst_alias = registry.alias(dst_ip) if dst_ip else None

                if pkt.haslayer(TCP):
                    tcp = pkt[TCP]
                    flags_str = str(tcp.flags)
                    event_hint = None
                    if flags_str == "S":
                        event_hint = "tcp_syn"
                    elif flags_str == "SA":
                        event_hint = "tcp_syn_ack"
                    elif "R" in flags_str:
                        event_hint = "tcp_rst"
                    elif flags_str == "A":
                        event_hint = "tcp_ack"

                    if event_hint in ("tcp_syn", "tcp_syn_ack", "tcp_rst"):
                        observations.append(
                            PcapObservation(
                                packet_number=pkt_idx,
                                ts=ts,
                                src_alias=src_alias,
                                dst_alias=dst_alias,
                                dst_port=int(tcp.dport),
                                protocol="TCP",
                                tcp_flags=flags_str,
                                event_hint=event_hint,
                            )
                        )
                elif pkt.haslayer(DNS):
                    dns = pkt[DNS]
                    event_hint = None
                    host_alias = None
                    if dns.qr == 1 and dns.rcode == 3:
                        event_hint = "dns_nxdomain"
                    elif dns.qr == 0:
                        event_hint = "dns_query"
                    try:
                        if dns.qd and dns.qd.qname:
                            qname = dns.qd.qname.decode("utf-8", errors="ignore").rstrip(".")
                            if qname:
                                host_alias = registry.alias(qname)
                    except Exception:
                        pass
                    if event_hint:
                        observations.append(
                            PcapObservation(
                                packet_number=pkt_idx,
                                ts=ts,
                                src_alias=src_alias,
                                dst_alias=dst_alias,
                                dst_port=int(pkt[UDP].dport) if pkt.haslayer(UDP) else 53,
                                protocol="DNS",
                                event_hint=event_hint,
                                host_hint_alias=host_alias,
                            )
                        )
    except PcapValidationError:
        raise
    except Exception as exc:
        raise PcapValidationError("PCAP_PARSE_ERROR", f"Unable to parse classic PCAP file: {type(exc).__name__}") from exc

    notes.append("Packet metadata is supporting context only and cannot establish an encrypted HTTP status code.")
    return ParsedPcapResult(
        observations=observations,
        packets_inspected=packets_inspected,
        packets_retained=len(observations),
        notes=notes,
    )

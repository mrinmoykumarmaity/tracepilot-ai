"""Redaction utilities: strict allowlist, credential/secret stripping, query removal, case-local peer aliases."""

from __future__ import annotations

import ipaddress
import re
from typing import Optional
from urllib.parse import urlsplit

# Regex patterns to scrub accidental secrets from free-text fields before display, export, logging, or LLM use
_SECRET_PATTERNS = [
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-+/=]{8,}"),
    re.compile(r"(?i)(api[_-]?key|token|secret|password|authorization|cookie|set-cookie)\s*[:=]\s*[^\s,;\"']+"),
    re.compile(r"\bsk-[A-Za-z0-9_\-]{12,}\b"),
    re.compile(r"\bgsk_[A-Za-z0-9_\-]{12,}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_\-]+\.eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\b"),  # JWT
    re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),  # emails
]

_IPV4_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
_IPV6_RE = re.compile(r"\b(?:[0-9a-fA-F]{1,4}:){2,7}[0-9a-fA-F]{1,4}\b")
_QUERY_RE = re.compile(r"\?[^\s\"']+")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class PeerAliasRegistry:
    """Assigns stable case-local pseudonymous aliases to peers, hosts, and IP addresses."""

    def __init__(self) -> None:
        self._by_raw: dict[str, str] = {}
        self._counter = 0

    def alias(self, raw_peer: Optional[str]) -> Optional[str]:
        if raw_peer is None:
            return None
        normalized = strip_query_and_control(str(raw_peer)).strip().lower()
        if not normalized:
            return None
        if normalized not in self._by_raw:
            self._counter += 1
            # Keep synthetic documentation domain api.example identifiable as peer-1 while mapping IPs/private hosts
            self._by_raw[normalized] = f"peer-{self._counter:02d}"
        return self._by_raw[normalized]

    def has_raw(self, raw_peer: str) -> bool:
        return strip_query_and_control(str(raw_peer)).strip().lower() in self._by_raw

    def lookup_alias(self, raw_peer: str) -> Optional[str]:
        return self._by_raw.get(strip_query_and_control(str(raw_peer)).strip().lower())

    def reverse_map(self) -> dict[str, str]:
        """Returns alias -> safe category summary (never exposing raw IPs)."""
        out: dict[str, str] = {}
        for raw, alias in self._by_raw.items():
            if is_ip_address(raw):
                out[alias] = "redacted-ip"
            else:
                out[alias] = "redacted-host"
        return out


def is_ip_address(value: str) -> bool:
    try:
        ipaddress.ip_address(value.strip())
        return True
    except ValueError:
        return False


def strip_query_and_control(text: str) -> str:
    cleaned = _CONTROL_RE.sub("", text)
    cleaned = _QUERY_RE.sub("?[REDACTED]", cleaned)
    return cleaned


def sanitize_path(raw_path: Optional[str]) -> Optional[str]:
    if not raw_path:
        return None
    parts = urlsplit(str(raw_path).strip())
    path = _CONTROL_RE.sub("", parts.path or "/")
    path = _IPV4_RE.sub("[IP]", path)
    path = _IPV6_RE.sub("[IP]", path)
    # Truncate path length and strip potential token segments (>28 base64ish chars)
    segments = []
    for seg in path.split("/"):
        if len(seg) > 28 and re.fullmatch(r"[A-Za-z0-9._\-]+", seg):
            segments.append("[REDACTED]")
        else:
            segments.append(seg)
    result = "/".join(segments)
    return result[:120]


def redact_text(value: str, max_len: int = 300) -> str:
    """Scrub credentials, tokens, cookies, emails, query strings, and IPs from untrusted text."""
    text = strip_query_and_control(str(value))
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub("[REDACTED]", text)
    text = _IPV4_RE.sub("[REDACTED_IP]", text)
    text = _IPV6_RE.sub("[REDACTED_IP]", text)
    text = " ".join(text.split())
    return text[:max_len]


def safe_identifier(value: Optional[str], max_len: int = 64) -> Optional[str]:
    """Allow only safe identifier characters for service, attempt_id, dependency, error_code."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    # Strip query strings or credentials if embedded accidentally
    text = redact_text(text, max_len=max_len)
    cleaned = re.sub(r"[^A-Za-z0-9._:/\-]", "_", text)
    return cleaned[:max_len]

"""Domain constants, classification mappings, operating limits, and version identifiers."""

from __future__ import annotations

RULES_VERSION = "rules-v1.0.0"
PROMPT_VERSION = "prompt-v1.0.0"
INDEX_VERSION = "runbooks-v1.0.0"
RUNBOOK_ACTIVE_VERSION = "v1"

# Operating limits from PRD/TRD
LIMITS = {
    "MAX_LOG_BYTES": 10 * 1024 * 1024,       # 10 MiB
    "MAX_LOG_ROWS": 50_000,
    "MAX_PCAP_BYTES": 25 * 1024 * 1024,      # 25 MiB
    "MAX_PCAP_PACKETS": 100_000,
    "MAX_ACTIVE_CASES_PER_OWNER": 2,
    "JOB_LEASE_SECONDS": 15,
    "JOB_HEARTBEAT_SECONDS": 5,
    "JOB_DEADLINE_SECONDS": 60,
    "JOB_MAX_RETRIES": 1,
    "AI_TIMEOUT_SECONDS": 10,
    "PCAP_MATCH_WINDOW_SECONDS": 2.0,
    "CLASSIFIER_MIN_FAILURES": 3,
    "CLASSIFIER_DOMINANCE_THRESHOLD": 0.70,
    "CHUNK_MAX_TOKENS": 350,
    "CHUNK_OVERLAP_TOKENS": 50,
    "RAG_TOP_K": 3,
    "RAW_RETENTION_HOURS": 24,
    "CASE_RETENTION_DAYS": 7,
    "DELETE_PURGE_MINUTES": 15,
}

# Canonical 8 failure classes
FAILURE_CLASSES = (
    "rate_limit",
    "auth_rejected",
    "upstream_503",
    "request_timeout",
    "dns_name_error",
    "tcp_refused",
    "tls_cert_error",
    "db_pool_timeout",
)

ALL_CLASSIFICATIONS = FAILURE_CLASSES + ("healthy", "inconclusive")

STATUS_TO_CLASS: dict[int, str] = {
    429: "rate_limit",
    401: "auth_rejected",
    503: "upstream_503",
}

ERROR_CODE_TO_CLASS: dict[str, str] = {
    "TIMEOUT": "request_timeout",
    "DNS_NXDOMAIN": "dns_name_error",
    "ECONNREFUSED": "tcp_refused",
    "CERT_VERIFY_FAILED": "tls_cert_error",
    "POOL_TIMEOUT": "db_pool_timeout",
}

CLASS_LABELS: dict[str, str] = {
    "rate_limit": "Rate Limiting (HTTP 429)",
    "auth_rejected": "Authentication Rejected (HTTP 401)",
    "upstream_503": "Upstream Unavailable (HTTP 503)",
    "request_timeout": "Request Timeout",
    "dns_name_error": "DNS Name Error (NXDOMAIN)",
    "tcp_refused": "TCP Connection Refused",
    "tls_cert_error": "TLS Certificate Error",
    "db_pool_timeout": "Database Pool Timeout",
    "healthy": "Healthy (Zero Failures)",
    "inconclusive": "Inconclusive",
}

CLASS_TO_RUNBOOK_ID: dict[str, str] = {
    "rate_limit": "R01",
    "auth_rejected": "R02",
    "upstream_503": "R03",
    "request_timeout": "R04",
    "dns_name_error": "R05",
    "tcp_refused": "R06",
    "tls_cert_error": "R07",
    "db_pool_timeout": "R08",
}

CLASS_ACTION_CODES: dict[str, str] = {
    "rate_limit": "CHECK_QUOTA",
    "auth_rejected": "CHECK_CREDENTIALS",
    "upstream_503": "CHECK_DEPENDENCY_STATUS",
    "request_timeout": "CHECK_DEADLINE_LATENCY",
    "dns_name_error": "CHECK_DNS_CONFIG",
    "tcp_refused": "CHECK_LISTENER_PORT",
    "tls_cert_error": "CHECK_TLS_CERT",
    "db_pool_timeout": "CHECK_DB_POOL",
}

# Approved static wording for missing-evidence guidance
MISSING_EVIDENCE_BY_CLASS: dict[str, str] = {
    "upstream_503": "dependency log for the upstream service returning HTTP 503",
    "request_timeout": "client timeout configuration and downstream latency traces",
    "rate_limit": "provider quota usage metrics and client concurrency logs",
    "auth_rejected": "token issuer logs and credential rotation history (never share raw secrets)",
    "dns_name_error": "configured hostname and DNS resolver response logs",
    "tcp_refused": "target host/port configuration and destination service listener status",
    "tls_cert_error": "server certificate chain metadata and client system clock status",
    "db_pool_timeout": "database connection pool metrics, wait times, and slow-query logs",
    "default": "application response log covering the full incident window and relevant dependency logs",
}

# Allowlisted log record fields (all others are dropped during redaction)
ALLOWED_LOG_FIELDS = frozenset({
    "ts",
    "service",
    "attempt_id",
    "status",
    "error_code",
    "latency_ms",
    "retry_after_s",
    "peer",
    "dependency",
    "method",
    "path",
})

# Magic bytes for rejecting disallowed uploads / archives / PCAPNG
PCAP_CLASSIC_MAGICS = (
    b"\xd4\xc3\xb2\xa1",  # little-endian microsecond
    b"\xa1\xb2\xc3\xd4",  # big-endian microsecond
    b"\x4d\x3c\xb2\xa1",  # little-endian nanosecond
    b"\xa1\xb2\x3c\x4d",  # big-endian nanosecond
)
PCAPNG_MAGIC = b"\x0a\x0d\x0d\x0a"
ARCHIVE_MAGICS = (
    b"PK\x03\x04",        # zip
    b"PK\x05\x06",        # empty zip
    b"\x1f\x8b",          # gzip
    b"BZh",               # bzip2
    b"\xfd7zXZ\x00",      # xz
    b"7z\xbc\xaf\x27\x1c",# 7z
    b"Rar!\x1a\x07",      # rar
)

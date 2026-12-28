"""Bounded UTF-8 JSONL application log parser with UTC normalization, deduplication, and redaction."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .constants import (
    ARCHIVE_MAGICS,
    ERROR_CODE_TO_CLASS,
    LIMITS,
    PCAPNG_MAGIC,
    PCAP_CLASSIC_MAGICS,
    STATUS_TO_CLASS,
)
from .redaction import PeerAliasRegistry, redact_text, safe_identifier, sanitize_path
from .schemas import InputQuality, RedactedAttempt, SkippedLine


class LogValidationError(ValueError):
    """Raised when an uploaded log fails hard validation before or during parsing."""

    def __init__(self, error_code: str, message: str) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.message = message


@dataclass
class ParsedLogResult:
    attempts: list[RedactedAttempt]
    quality: InputQuality
    peer_registry: PeerAliasRegistry
    conflicting_attempts: list[dict]
    raw_peer_by_alias: dict[str, str]


def parse_utc_timestamp(raw_ts: object) -> datetime:
    """Parse a timezone-aware ISO-8601 timestamp and convert to UTC."""
    if not isinstance(raw_ts, str) or not raw_ts.strip():
        raise ValueError("Missing or non-string ts field")
    text = raw_ts.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("Timestamp must include a timezone offset")
    return dt.astimezone(timezone.utc)


def ensure_utc(dt: datetime) -> datetime:
    """Interpret naive DB datetimes (e.g. from SQLite) strictly as UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def validate_log_bytes_header(data: bytes) -> None:
    """Reject archives, PCAP/PCAPNG, binary files, and oversized inputs."""
    if len(data) == 0:
        raise LogValidationError("EMPTY_LOG", "Application log file is empty.")
    if len(data) > LIMITS["MAX_LOG_BYTES"]:
        raise LogValidationError("LOG_TOO_LARGE", "Application log exceeds the 10 MiB limit.")
    for magic in ARCHIVE_MAGICS:
        if data.startswith(magic):
            raise LogValidationError("ARCHIVE_REJECTED", "Archive files are not supported. Upload a plain UTF-8 .jsonl file.")
    if data.startswith(PCAPNG_MAGIC) or any(data.startswith(m) for m in PCAP_CLASSIC_MAGICS):
        raise LogValidationError("WRONG_FILE_TYPE", "Expected a UTF-8 JSONL application log, not a packet capture.")
    if b"\x00" in data[:4096]:
        raise LogValidationError("BINARY_FILE_REJECTED", "Binary content detected. Upload a valid UTF-8 JSONL file.")


def _classify_single_attempt(status: Optional[int], error_code: Optional[str]) -> tuple[bool, Optional[str], Optional[str]]:
    """Return (is_failure, class_label, conflict_reason) for one attempt record."""
    has_status_failure = status is not None and status >= 400
    has_error_code = bool(error_code)
    is_failure = has_status_failure or has_error_code

    status_class = STATUS_TO_CLASS.get(status) if status is not None else None
    code_class = ERROR_CODE_TO_CLASS.get(error_code.upper()) if error_code else None

    # Conflicting recognized signals on the same attempt -> unclassified
    if status_class and code_class and status_class != code_class:
        return True, "unclassified", f"conflicting_signals:{status_class}+{code_class}"

    # Success HTTP status paired with an explicit error_code is conflicting
    if status is not None and status < 400 and has_error_code:
        return True, "unclassified", f"conflicting_status_and_error:{status}+{error_code}"

    if status_class:
        return True, status_class, None
    if code_class:
        return True, code_class, None
    if is_failure:
        return True, "unclassified", None
    return False, None, None


def _signature(attempt: RedactedAttempt) -> tuple:
    return (
        attempt.ts.isoformat(),
        attempt.status,
        attempt.error_code,
        attempt.latency_ms,
        attempt.retry_after_s,
    )


def parse_jsonl_file(
    file_path: Path,
    window_start: datetime,
    window_end: datetime,
    expected_service: Optional[str] = None,
    peer_registry: Optional[PeerAliasRegistry] = None,
) -> ParsedLogResult:
    """Parse a UTF-8 JSONL file in bounded mode using [window_start, window_end) UTC."""
    if not file_path.exists():
        raise LogValidationError("LOG_MISSING", "Application log file was not found.")

    size = file_path.stat().st_size
    if size == 0:
        raise LogValidationError("EMPTY_LOG", "Application log file is empty.")
    if size > LIMITS["MAX_LOG_BYTES"]:
        raise LogValidationError("LOG_TOO_LARGE", "Application log exceeds the 10 MiB limit.")

    with file_path.open("rb") as fh:
        header = fh.read(4096)
    validate_log_bytes_header(header)

    ws = ensure_utc(window_start)
    we = ensure_utc(window_end)
    if we <= ws:
        raise LogValidationError("INVALID_WINDOW", "Window end must be strictly after window start.")

    registry = peer_registry or PeerAliasRegistry()
    raw_peer_by_alias: dict[str, str] = {}
    quality = InputQuality()
    seen_by_key: dict[tuple[str, str], RedactedAttempt] = {}
    conflicting_keys: set[tuple[str, str]] = set()
    conflicting_attempts: list[dict] = []

    try:
        with file_path.open("r", encoding="utf-8", errors="strict") as fh:
            for line_number, raw_line in enumerate(fh, start=1):
                if line_number > LIMITS["MAX_LOG_ROWS"]:
                    raise LogValidationError(
                        "TOO_MANY_ROWS",
                        f"Application log exceeds the {LIMITS['MAX_LOG_ROWS']:,} row limit.",
                    )

                stripped = raw_line.strip()
                if not stripped:
                    quality.total_lines += 1
                    quality.skipped_lines += 1
                    if len(quality.skipped_samples) < 50:
                        quality.skipped_samples.append(SkippedLine(line_number=line_number, reason="blank_line"))
                    continue

                quality.total_lines += 1

                try:
                    record = json.loads(stripped)
                except json.JSONDecodeError:
                    quality.skipped_lines += 1
                    if len(quality.skipped_samples) < 50:
                        quality.skipped_samples.append(SkippedLine(line_number=line_number, reason="malformed_json"))
                    continue

                if not isinstance(record, dict):
                    quality.skipped_lines += 1
                    if len(quality.skipped_samples) < 50:
                        quality.skipped_samples.append(SkippedLine(line_number=line_number, reason="expected_json_object"))
                    continue

                # Required: timezone-aware ts
                try:
                    ts = parse_utc_timestamp(record.get("ts"))
                except ValueError as exc:
                    quality.skipped_lines += 1
                    if len(quality.skipped_samples) < 50:
                        quality.skipped_samples.append(SkippedLine(line_number=line_number, reason=f"invalid_ts:{redact_text(str(exc), 60)}"))
                    continue

                # Required: service and attempt_id
                service = safe_identifier(record.get("service"))
                attempt_id = safe_identifier(record.get("attempt_id"))
                if not service or not attempt_id:
                    quality.skipped_lines += 1
                    if len(quality.skipped_samples) < 50:
                        quality.skipped_samples.append(SkippedLine(line_number=line_number, reason="missing_service_or_attempt_id"))
                    continue

                # Required: status OR error_code
                raw_status = record.get("status")
                raw_error_code = record.get("error_code")
                status: Optional[int] = None
                if raw_status is not None:
                    if isinstance(raw_status, bool) or not isinstance(raw_status, int) or not (100 <= raw_status <= 599):
                        quality.skipped_lines += 1
                        if len(quality.skipped_samples) < 50:
                            quality.skipped_samples.append(SkippedLine(line_number=line_number, reason="invalid_status_code"))
                        continue
                    status = raw_status

                error_code: Optional[str] = None
                if raw_error_code is not None:
                    cleaned_code = safe_identifier(str(raw_error_code), max_len=48)
                    if cleaned_code:
                        error_code = cleaned_code.upper()

                if status is None and not error_code:
                    quality.skipped_lines += 1
                    if len(quality.skipped_samples) < 50:
                        quality.skipped_samples.append(SkippedLine(line_number=line_number, reason="missing_status_and_error_code"))
                    continue

                # Optional fields (allowlist only; drop bodies, cookies, headers, tokens, query strings)
                latency_ms: Optional[float] = None
                raw_latency = record.get("latency_ms")
                if raw_latency is not None and not isinstance(raw_latency, bool):
                    try:
                        val = float(raw_latency)
                        if 0 <= val <= 3_600_000:
                            latency_ms = round(val, 2)
                    except (TypeError, ValueError):
                        pass

                retry_after_s: Optional[int] = None
                raw_retry = record.get("retry_after_s")
                if raw_retry is not None and not isinstance(raw_retry, bool):
                    try:
                        val_i = int(raw_retry)
                        if 0 <= val_i <= 86_400:
                            retry_after_s = val_i
                    except (TypeError, ValueError):
                        pass

                raw_peer = record.get("peer")
                peer_alias = registry.alias(str(raw_peer)) if raw_peer else None
                if peer_alias and raw_peer:
                    # Kept only in-memory inside the worker for clock-aligned PCAP matching; never persisted or displayed
                    raw_peer_by_alias[peer_alias] = str(raw_peer).strip().lower()

                dependency = safe_identifier(record.get("dependency")) if record.get("dependency") else None
                raw_method = record.get("method")
                method = safe_identifier(str(raw_method).upper(), max_len=12) if raw_method else None
                path_sanitized = sanitize_path(record.get("path")) if record.get("path") else None

                # Window filter: [start, end)
                if not (ws <= ts < we):
                    quality.out_of_window_rows += 1
                    continue

                # Service filter if explicitly requested
                if expected_service and service.lower() != expected_service.strip().lower():
                    quality.skipped_lines += 1
                    if len(quality.skipped_samples) < 50:
                        quality.skipped_samples.append(SkippedLine(line_number=line_number, reason="service_mismatch"))
                    continue

                is_failure, attempt_class, conflict_reason = _classify_single_attempt(status, error_code)
                minute_bucket = ts.replace(second=0, microsecond=0).strftime("%Y-%m-%dT%H:%M:00Z")

                attempt = RedactedAttempt(
                    line_number=line_number,
                    ts=ts,
                    minute_bucket=minute_bucket,
                    service=service,
                    attempt_id=attempt_id,
                    status=status,
                    error_code=error_code,
                    latency_ms=latency_ms,
                    retry_after_s=retry_after_s,
                    peer_alias=peer_alias,
                    dependency=dependency,
                    method=method,
                    path_sanitized=path_sanitized,
                    is_failure=is_failure,
                    classification=attempt_class,
                    conflict_reason=conflict_reason,
                )

                dedup_key = (service.lower(), attempt_id)
                if dedup_key in conflicting_keys:
                    quality.conflicting_duplicate_rows += 1
                    conflicting_attempts.append({"line_number": line_number, "attempt_id": attempt_id, "service": service})
                    continue

                if dedup_key in seen_by_key:
                    existing = seen_by_key[dedup_key]
                    if _signature(existing) == _signature(attempt):
                        quality.duplicate_rows += 1
                        continue
                    # Conflicting duplicate: exclude both existing and new record and flag lines
                    del seen_by_key[dedup_key]
                    conflicting_keys.add(dedup_key)
                    quality.conflicting_duplicate_rows += 2
                    conflicting_attempts.append({"line_number": existing.line_number, "attempt_id": attempt_id, "service": service})
                    conflicting_attempts.append({"line_number": line_number, "attempt_id": attempt_id, "service": service})
                    continue

                seen_by_key[dedup_key] = attempt
    except UnicodeDecodeError as exc:
        raise LogValidationError("INVALID_ENCODING", "Application log must be valid UTF-8 encoded text.") from exc

    attempts = sorted(seen_by_key.values(), key=lambda a: (a.ts, a.line_number))
    quality.accepted_rows = len(attempts)

    if not attempts:
        raise LogValidationError(
            "NO_VALID_IN_WINDOW_ROWS",
            "No valid application log records remained inside the selected UTC window.",
        )

    if quality.skipped_lines > 0:
        quality.notes.append(f"{quality.skipped_lines} malformed or invalid line(s) were skipped and excluded from totals.")
    if quality.duplicate_rows > 0:
        quality.notes.append(f"{quality.duplicate_rows} identical duplicate row(s) were deduplicated.")
    if quality.conflicting_duplicate_rows > 0:
        quality.notes.append(f"{quality.conflicting_duplicate_rows} conflicting duplicate row(s) were excluded and flagged.")
    if quality.out_of_window_rows > 0:
        quality.notes.append(f"{quality.out_of_window_rows} row(s) fell outside the UTC window [start, end) and were excluded.")

    return ParsedLogResult(
        attempts=attempts,
        quality=quality,
        peer_registry=registry,
        conflicting_attempts=conflicting_attempts,
        raw_peer_by_alias=raw_peer_by_alias,
    )

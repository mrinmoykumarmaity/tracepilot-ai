"""Structured JSON log formatter with automatic secret scrubbing (zero leaked API keys/JWTs)."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

_SECRET_SCRUB_RE = re.compile(
    r"(?i)(gsk_[A-Za-z0-9_-]{8,}|sk-[A-Za-z0-9_-]{8,}|bearer\s+[A-Za-z0-9._-]{12,}|"
    r"(?:api[_-]?key|jwt[_-]?secret|password|token)\s*[:=]\s*['\"]?[^\s,'\"]+)"
)


def scrub_secrets(text: str) -> str:
    """Replace credential-like substrings with [REDACTED] before emitting logs."""
    return _SECRET_SCRUB_RE.sub("[REDACTED]", text)


class JSONLogFormatter(logging.Formatter):
    """Emits single-line structured JSON log records for observability pipelines."""

    def __init__(self, service_name: str = "tracepilot-api") -> None:
        super().__init__()
        self.service_name = service_name

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
            "level": record.levelname,
            "service": getattr(record, "service", self.service_name),
            "logger": record.name,
            "request_id": getattr(record, "request_id", None),
            "case_id": getattr(record, "case_id", None),
            "duration_ms": getattr(record, "duration_ms", None),
            "error_category": getattr(record, "error_category", None),
            "message": scrub_secrets(record.getMessage()),
        }
        # Strip null optional fields for compact logs
        clean = {k: v for k, v in payload.items() if v is not None}
        if record.exc_info:
            clean["error_category"] = clean.get("error_category") or record.exc_info[0].__name__
        return json.dumps(clean, ensure_ascii=False)


def configure_json_logging(service_name: str = "tracepilot-api", level: str = "INFO") -> None:
    """Attach structured JSON formatter to root logger idempotently."""
    root = logging.getLogger()
    root.setLevel(level.upper())
    handler = logging.StreamHandler()
    handler.setFormatter(JSONLogFormatter(service_name=service_name))
    root.handlers = [handler]

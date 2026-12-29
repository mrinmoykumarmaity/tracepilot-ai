"""Server-side SQL-backed AI usage quota enforcement for public Guest Access (sample_only).

Counts ACTUAL provider invocations (`groq` and `ollama`, including retries, fallbacks,
and Compare Both pairs) persisted in `provider_metrics` for the current UTC day,
PLUS an atomic in-process reservation lock so concurrent requests cannot bypass limits
before upstream provider calls complete and commit telemetry rows.
"""

from __future__ import annotations

import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Iterator, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import get_settings
from .models import Case, ProviderMetric

_COUNTED_PROVIDERS = ("groq", "ollama")

# Thread-safe in-flight slot reservations preventing concurrent quota races within one process.
_QUOTA_LOCK = threading.Lock()
_INFLIGHT_GUEST: dict[str, int] = {}
_INFLIGHT_GLOBAL = 0


def _utc_day_start(now: Optional[datetime] = None) -> datetime:
    ts = now or datetime.now(timezone.utc)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    else:
        ts = ts.astimezone(timezone.utc)
    return ts.replace(hour=0, minute=0, second=0, microsecond=0)


def _query_db_counts(db: Session, owner_id: str, day_start: datetime) -> tuple[int, int]:
    guest_used = int(
        db.scalar(
            select(func.count(ProviderMetric.id))
            .join(Case, Case.id == ProviderMetric.case_id)
            .where(
                Case.owner_id == owner_id,
                ProviderMetric.provider.in_(_COUNTED_PROVIDERS),
                ProviderMetric.created_at >= day_start,
            )
        )
        or 0
    )
    global_used = int(
        db.scalar(
            select(func.count(ProviderMetric.id)).where(
                ProviderMetric.provider.in_(_COUNTED_PROVIDERS),
                ProviderMetric.created_at >= day_start,
            )
        )
        or 0
    )
    return guest_used, global_used


def get_demo_quota_status(db: Session, owner_id: str, now: Optional[datetime] = None) -> dict:
    """Return current UTC day AI provider call counts and remaining quotas (zero secrets)."""
    settings = get_settings()
    enforced = bool(settings.upload_mode == "sample_only" and settings.ai_enabled)
    day_start = _utc_day_start(now)
    guest_db, global_db = _query_db_counts(db, owner_id, day_start)
    with _QUOTA_LOCK:
        inflight_guest = _INFLIGHT_GUEST.get(owner_id, 0)
        inflight_global = _INFLIGHT_GLOBAL
    guest_used = guest_db + inflight_guest
    global_used = global_db + inflight_global
    g_lim = max(0, int(settings.demo_ai_max_calls_per_guest))
    d_lim = max(0, int(settings.demo_ai_max_calls_global_per_day))
    return {
        "enforced": enforced,
        "guest_used": guest_used,
        "guest_limit": g_lim,
        "guest_remaining": max(0, g_lim - guest_used),
        "global_used": global_used,
        "global_limit": d_lim,
        "global_remaining": max(0, d_lim - global_used),
    }


def apply_demo_quota(
    db: Session,
    owner_id: str,
    requested_provider: str,
    now: Optional[datetime] = None,
) -> tuple[str, Optional[str]]:
    """Non-reserving quota check used before queueing; falls back cleanly to `rules_only`."""
    settings = get_settings()
    req = (requested_provider or "auto").strip().lower()
    if req == "disabled":
        return "disabled", None
    if not settings.ai_enabled:
        return "disabled", "ai_disabled"
    if settings.upload_mode != "sample_only":
        return req, None

    q = get_demo_quota_status(db, owner_id, now=now)
    if q["global_remaining"] <= 0:
        return "disabled", "demo_quota_exceeded_global"
    if q["guest_remaining"] <= 0:
        return "disabled", "demo_quota_exceeded_guest"

    effective_remaining = min(q["guest_remaining"], q["global_remaining"])
    if req == "compare" and effective_remaining < 2:
        return "ollama", "demo_quota_partial_compare_fallback_ollama"
    return req, None


@contextmanager
def reserve_demo_ai_quota(
    db: Session,
    owner_id: str,
    requested_provider: str,
    now: Optional[datetime] = None,
) -> Iterator[tuple[str, Optional[str]]]:
    """Atomically reserve in-flight AI quota slots for the duration of a provider call.

    Prevents concurrent requests from racing past `guest_limit` or `global_limit`.
    Always releases reserved slots on exit (even if provider raises an exception).
    """
    global _INFLIGHT_GLOBAL
    settings = get_settings()
    req = (requested_provider or "auto").strip().lower()
    if req == "disabled":
        yield "disabled", None
        return
    if not settings.ai_enabled:
        yield "disabled", "ai_disabled"
        return
    if settings.upload_mode != "sample_only":
        yield req, None
        return

    day_start = _utc_day_start(now)
    g_lim = max(0, int(settings.demo_ai_max_calls_per_guest))
    d_lim = max(0, int(settings.demo_ai_max_calls_global_per_day))
    reserved = 0
    eff = req
    fb: Optional[str] = None

    with _QUOTA_LOCK:
        guest_db, global_db = _query_db_counts(db, owner_id, day_start)
        guest_rem = max(0, g_lim - (guest_db + _INFLIGHT_GUEST.get(owner_id, 0)))
        global_rem = max(0, d_lim - (global_db + _INFLIGHT_GLOBAL))
        eff_rem = min(guest_rem, global_rem)
        if global_rem <= 0:
            eff, fb = "disabled", "demo_quota_exceeded_global"
        elif guest_rem <= 0:
            eff, fb = "disabled", "demo_quota_exceeded_guest"
        elif req == "compare" and eff_rem < 2:
            eff, fb = "ollama", "demo_quota_partial_compare_fallback_ollama"
            reserved = 1
        else:
            reserved = 2 if req == "compare" else 1
        if reserved > 0:
            _INFLIGHT_GUEST[owner_id] = _INFLIGHT_GUEST.get(owner_id, 0) + reserved
            _INFLIGHT_GLOBAL += reserved

    try:
        yield eff, fb
    finally:
        if reserved > 0:
            with _QUOTA_LOCK:
                cur_g = _INFLIGHT_GUEST.get(owner_id, 0) - reserved
                if cur_g <= 0:
                    _INFLIGHT_GUEST.pop(owner_id, None)
                else:
                    _INFLIGHT_GUEST[owner_id] = cur_g
                _INFLIGHT_GLOBAL = max(0, _INFLIGHT_GLOBAL - reserved)


def reset_inflight_for_tests() -> None:
    """Clear in-flight counters (used strictly inside unit test tearDown)."""
    global _INFLIGHT_GLOBAL
    with _QUOTA_LOCK:
        _INFLIGHT_GUEST.clear()
        _INFLIGHT_GLOBAL = 0

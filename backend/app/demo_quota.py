"""Cross-process atomic SQL-backed AI usage quota enforcement for public Guest Access (sample_only).

Coordinates BOTH `api` (reanalyze / chatbot) and `worker` (investigation report) processes
using the shared `ai_quota_buckets` table:
- MySQL 8.4: `SELECT ... FOR UPDATE` in ascending `bucket_key` order (deadlock-free).
- SQLite:    atomic conditional `UPDATE` inside SQLite's write lock (works across OS processes).

Legacy `provider_metrics` counts are reconciled via `max(bucket_used, metrics_used)` so
pre-migration calls are never under-counted.
Never raises 500 on exhaustion; callers fall back cleanly to deterministic `rules_only`.
"""

from __future__ import annotations

import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Iterator, Optional

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from .config import get_settings
from .models import AIQuotaBucket, Case, ProviderMetric

_COUNTED_PROVIDERS = ("groq", "ollama")
_LOCAL_LOCK = threading.Lock()


def _utc_now(now: Optional[datetime] = None) -> datetime:
    ts = now or datetime.now(timezone.utc)
    if ts.tzinfo is None:
        return ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(timezone.utc)


def _utc_day_start(now: Optional[datetime] = None) -> datetime:
    ts = _utc_now(now)
    return ts.replace(hour=0, minute=0, second=0, microsecond=0)


def _bucket_keys(owner_id: str, day_str: str) -> tuple[str, str]:
    return f"global:{day_str}", f"guest:{day_str}:{owner_id[:96]}"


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


def _ensure_bucket(db: Session, key: str, day_str: str, scope: str, baseline: int, ts: datetime) -> None:
    if db.get(AIQuotaBucket, key) is not None:
        return
    try:
        db.add(AIQuotaBucket(bucket_key=key, day_utc=day_str, scope=scope, used_count=baseline, updated_at=ts))
        db.commit()
    except IntegrityError:
        db.rollback()
    except OperationalError:
        db.rollback()


def _try_atomic_reserve_sql(
    db: Session,
    owner_id: str,
    requested_provider: str,
    now: Optional[datetime] = None,
) -> tuple[str, Optional[str], int, str, str]:
    """Atomically reserve `1` (or `2` for compare) slots in SQL `ai_quota_buckets`.

    Returns `(effective_provider, fallback_reason, reserved_count, global_key, guest_key)`.
    """
    settings = get_settings()
    ts = _utc_now(now)
    day_start = _utc_day_start(ts)
    day_str = day_start.strftime("%Y-%m-%d")
    global_key, guest_key = _bucket_keys(owner_id, day_str)
    g_lim = max(0, int(settings.demo_ai_max_calls_per_guest))
    d_lim = max(0, int(settings.demo_ai_max_calls_global_per_day))
    req = (requested_provider or "auto").strip().lower()

    guest_metrics, global_metrics = _query_db_counts(db, owner_id, day_start)
    _ensure_bucket(db, global_key, day_str, "global", global_metrics, ts)
    _ensure_bucket(db, guest_key, day_str, "guest", guest_metrics, ts)

    ordered_keys = sorted((global_key, guest_key))
    for _attempt in range(5):
        try:
            stmt = select(AIQuotaBucket).where(AIQuotaBucket.bucket_key.in_(ordered_keys)).order_by(AIQuotaBucket.bucket_key.asc())
            if settings.is_mysql:
                stmt = stmt.with_for_update()
            rows = {r.bucket_key: r for r in db.scalars(stmt).all()}
            g_row = rows.get(global_key)
            u_row = rows.get(guest_key)
            if g_row is None or u_row is None:
                db.rollback()
                _ensure_bucket(db, global_key, day_str, "global", global_metrics, ts)
                _ensure_bucket(db, guest_key, day_str, "guest", guest_metrics, ts)
                continue

            cur_global = max(int(g_row.used_count), global_metrics)
            cur_guest = max(int(u_row.used_count), guest_metrics)
            global_rem = max(0, d_lim - cur_global)
            guest_rem = max(0, g_lim - cur_guest)
            eff_rem = min(global_rem, guest_rem)

            if global_rem <= 0:
                db.rollback()
                return "disabled", "demo_quota_exceeded_global", 0, global_key, guest_key
            if guest_rem <= 0:
                db.rollback()
                return "disabled", "demo_quota_exceeded_guest", 0, global_key, guest_key

            if req == "compare" and eff_rem < 2:
                eff, fb, need = "ollama", "demo_quota_partial_compare_fallback_ollama", 1
            elif req == "compare":
                eff, fb, need = "compare", None, 2
            else:
                eff, fb, need = req, None, 1

            if settings.is_mysql:
                g_row.used_count = cur_global + need
                g_row.updated_at = ts
                u_row.used_count = cur_guest + need
                u_row.updated_at = ts
                db.commit()
                return eff, fb, need, global_key, guest_key

            # SQLite cross-process atomic conditional UPDATEs
            r_glob = db.execute(
                update(AIQuotaBucket)
                .where(AIQuotaBucket.bucket_key == global_key, AIQuotaBucket.used_count + need <= d_lim)
                .values(used_count=AIQuotaBucket.used_count + need, updated_at=ts)
            )
            if r_glob.rowcount != 1:
                db.rollback()
                return "disabled", "demo_quota_exceeded_global", 0, global_key, guest_key
            r_usr = db.execute(
                update(AIQuotaBucket)
                .where(AIQuotaBucket.bucket_key == guest_key, AIQuotaBucket.used_count + need <= g_lim)
                .values(used_count=AIQuotaBucket.used_count + need, updated_at=ts)
            )
            if r_usr.rowcount != 1:
                db.rollback()
                return "disabled", "demo_quota_exceeded_guest", 0, global_key, guest_key
            db.commit()
            return eff, fb, need, global_key, guest_key
        except OperationalError:
            db.rollback()
            continue

    return "disabled", "demo_quota_contention_fallback", 0, global_key, guest_key


def _refund_slots(db: Session, global_key: str, guest_key: str, count: int) -> None:
    if count <= 0:
        return
    try:
        for key in (global_key, guest_key):
            row = db.get(AIQuotaBucket, key)
            if row is not None:
                row.used_count = max(0, int(row.used_count) - count)
        db.commit()
    except Exception:
        db.rollback()


def get_demo_quota_status(db: Session, owner_id: str, now: Optional[datetime] = None) -> dict:
    """Return current UTC day AI provider call counts and remaining quotas (zero secrets)."""
    settings = get_settings()
    enforced = bool(settings.upload_mode == "sample_only" and settings.ai_enabled)
    day_start = _utc_day_start(now)
    day_str = day_start.strftime("%Y-%m-%d")
    global_key, guest_key = _bucket_keys(owner_id, day_str)
    guest_metrics, global_metrics = _query_db_counts(db, owner_id, day_start)
    try:
        g_row = db.get(AIQuotaBucket, global_key)
        u_row = db.get(AIQuotaBucket, guest_key)
        global_used = max(global_metrics, int(g_row.used_count) if g_row else 0)
        guest_used = max(guest_metrics, int(u_row.used_count) if u_row else 0)
    except Exception:
        global_used, guest_used = global_metrics, guest_metrics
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
    """Non-reserving quota pre-check used before queueing; falls back cleanly to `rules_only`."""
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
    """Atomically reserve SQL-backed AI quota slots across BOTH API and worker processes.

    On unhandled exception inside the `with` block, refunds the reserved slots cleanly.
    """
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

    with _LOCAL_LOCK:
        eff, fb, reserved, global_key, guest_key = _try_atomic_reserve_sql(db, owner_id, req, now=now)

    completed_normally = False
    try:
        yield eff, fb
        completed_normally = True
    finally:
        if not completed_normally and reserved > 0:
            _refund_slots(db, global_key, guest_key, reserved)


def reset_inflight_for_tests() -> None:
    """No-op compatibility helper retained for existing unit tests."""
    return None

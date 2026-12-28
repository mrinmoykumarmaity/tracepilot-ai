"""Private upload storage using random object keys, plus clock-controllable retention cleanup."""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .models import Case, Upload


def _storage_root() -> Path:
    root = Path(get_settings().private_storage_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def safe_resolve_object_key(object_key: str) -> Path:
    """Resolve an object key strictly inside the private storage directory (prevents path traversal)."""
    root = _storage_root()
    candidate = (root / object_key).resolve()
    if root not in candidate.parents and candidate != root:
        raise ValueError("Invalid object key path traversal attempt.")
    return candidate


def store_private_bytes(data: bytes, extension: str) -> tuple[str, str]:
    """Save raw bytes under a cryptographically random key. Returns (object_key, sha256_hex)."""
    ext = extension.lower().lstrip(".")
    if ext not in ("jsonl", "pcap"):
        raise ValueError(f"Unsupported upload extension: {ext}")
    object_key = f"{secrets.token_hex(20)}.{ext}"
    dest = safe_resolve_object_key(object_key)
    dest.write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    return object_key, digest


def remove_private_object(object_key: str) -> bool:
    """Delete a stored object file if present."""
    try:
        target = safe_resolve_object_key(object_key)
        if target.exists() and target.is_file():
            target.unlink()
            return True
    except Exception:
        pass
    return False


def cleanup_raw_uploads_for_case(db: Session, case_id: str, now: Optional[datetime] = None) -> int:
    """Remove raw upload files for a case immediately after terminal processing."""
    ts = now or datetime.now(timezone.utc)
    rows = db.scalars(
        select(Upload).where(Upload.case_id == case_id, Upload.deleted_at.is_(None))
    ).all()
    removed = 0
    for row in rows:
        remove_private_object(row.object_key)
        row.deleted_at = ts
        removed += 1
    return removed


def _utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def run_retention_sweep(db: Session, now: Optional[datetime] = None) -> dict[str, int]:
    """Clock-controllable retention and deletion purge sweep.

    1. Remove expired raw uploads (max 24 hours).
    2. Mark derived cases past 7-day expiry as deleted.
    3. Hard-purge cases deleted and past purge_after (15 minutes max).
    """
    ts = _utc(now) if now else datetime.now(timezone.utc)
    stats = {"raw_uploads_removed": 0, "cases_expired": 0, "cases_purged": 0}

    # 1. Expired raw uploads
    open_uploads = db.scalars(select(Upload).where(Upload.deleted_at.is_(None))).all()
    for up in open_uploads:
        if _utc(up.expires_at) <= ts:
            remove_private_object(up.object_key)
            up.deleted_at = ts
            stats["raw_uploads_removed"] += 1

    # 2. Expired cases (7 days)
    live_cases = db.scalars(select(Case).where(Case.deleted_at.is_(None))).all()
    purge_delay = timedelta(minutes=get_settings().delete_purge_minutes)
    for case in live_cases:
        if _utc(case.expires_at) <= ts:
            case.deleted_at = ts
            case.purge_after = ts + purge_delay
            stats["raw_uploads_removed"] += cleanup_raw_uploads_for_case(db, case.id, ts)
            stats["cases_expired"] += 1

    # 3. Hard-purge deleted cases whose purge window elapsed
    deleted_cases = db.scalars(
        select(Case).where(Case.deleted_at.is_not(None), Case.purge_after.is_not(None))
    ).all()
    for case in deleted_cases:
        if case.purge_after is not None and _utc(case.purge_after) <= ts:
            stats["raw_uploads_removed"] += cleanup_raw_uploads_for_case(db, case.id, ts)
            db.delete(case)
            stats["cases_purged"] += 1

    db.commit()
    return stats

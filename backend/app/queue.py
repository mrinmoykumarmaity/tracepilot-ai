"""Transactional job queue with 15s renewable lease, 5s heartbeat, 1 retry within 60s deadline, and atomic publish."""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import and_, or_, select, update
from sqlalchemy.orm import Session

from .config import get_settings
from .models import Case, Citation, Evidence, Job, Report
from .storage import cleanup_raw_uploads_for_case


def _utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def compute_backoff_seconds(tries: int, base_s: float = 2.0, cap_s: float = 15.0) -> float:
    """Bounded exponential backoff delay between retry attempts (e.g. 2s, 4s, ..., 15s)."""
    return min(cap_s, base_s * (2 ** max(0, tries - 1)))


def count_active_cases_for_owner(db: Session, owner_id: str) -> int:
    stmt = (
        select(Job.case_id)
        .join(Case, Case.id == Job.case_id)
        .where(
            Case.owner_id == owner_id,
            Case.deleted_at.is_(None),
            Job.state.in_(["queued", "running"]),
        )
    )
    return len(db.scalars(stmt).all())


def claim_next_job(db: Session, now: Optional[datetime] = None) -> Optional[Job]:
    """Claim one queued job or reclaim one lease-expired running job within its original deadline.

    Uses SELECT ... FOR UPDATE SKIP LOCKED on MySQL 8.4 and atomic conditional UPDATE on SQLite.
    Commits the claim before returning so processing never holds a DB lock.
    """
    settings = get_settings()
    ts = now or datetime.now(timezone.utc)
    lease_token = secrets.token_hex(16)
    lease_until = ts + timedelta(seconds=settings.job_lease_seconds)

    # First fail any running/queued job whose original deadline has passed
    active_jobs = db.scalars(
        select(Job).where(Job.state.in_(["queued", "running"]))
    ).all()
    expired_deadline_jobs = [j for j in active_jobs if _utc(j.deadline_at) <= ts]
    for stale in expired_deadline_jobs:
        stale.state = "failed"
        stale.stage = "failed"
        stale.lease_token = None
        stale.lease_expires_at = None
        stale.error_code = "JOB_DEADLINE_EXCEEDED"
        stale.error_message = "Investigation exceeded the 60-second processing deadline."
        stale.completed_at = ts
        cleanup_raw_uploads_for_case(db, stale.case_id, ts)
    if expired_deadline_jobs:
        db.commit()

    # Fail running jobs that expired their lease and already used their 1 retry (tries >= 2)
    running_jobs = db.scalars(
        select(Job).where(Job.state == "running", Job.tries >= 2)
    ).all()
    exhausted_jobs = [
        j for j in running_jobs if j.lease_expires_at is not None and _utc(j.lease_expires_at) <= ts
    ]
    for ex in exhausted_jobs:
        ex.state = "failed"
        ex.stage = "failed"
        ex.lease_token = None
        ex.lease_expires_at = None
        ex.error_code = "LEASE_RETRY_EXHAUSTED"
        ex.error_message = "Worker lease expired after maximum retry attempts."
        ex.completed_at = ts
        cleanup_raw_uploads_for_case(db, ex.case_id, ts)
    if exhausted_jobs:
        db.commit()

    claimable_cond = and_(
        Case.deleted_at.is_(None),
        Job.deadline_at > ts,
        Job.tries < 2,
        or_(
            Job.state == "queued",
            and_(
                Job.state == "running",
                Job.lease_expires_at.is_not(None),
                Job.lease_expires_at <= ts,
            ),
        ),
    )

    if settings.is_mysql:
        stmt = (
            select(Job)
            .join(Case, Case.id == Job.case_id)
            .where(claimable_cond)
            .order_by(Job.created_at.asc())
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        job = db.scalar(stmt)
        if job is None:
            return None
        job.state = "running"
        job.stage = "parsing"
        job.lease_token = lease_token
        job.lease_expires_at = lease_until
        job.heartbeat_at = ts
        job.tries += 1
        job.updated_at = ts
        db.commit()
        db.refresh(job)
        return job

    # SQLite fallback: compare deadlines in UTC Python (avoids naive/aware ORM evaluator errors)
    candidate_ids = db.scalars(
        select(Job.case_id)
        .join(Case, Case.id == Job.case_id)
        .where(
            Case.deleted_at.is_(None),
            Job.tries < 2,
            Job.state.in_(["queued", "running"]),
        )
        .order_by(Job.created_at.asc())
        .limit(20)
    ).all()

    for cid in candidate_ids:
        cand = db.get(Job, cid)
        if cand is None or _utc(cand.deadline_at) <= ts:
            continue
        if cand.state == "running" and (cand.lease_expires_at is None or _utc(cand.lease_expires_at) > ts):
            continue
        result = db.execute(
            update(Job)
            .where(
                Job.case_id == cid,
                Job.tries == cand.tries,
                Job.state == cand.state,
            )
            .values(
                state="running",
                stage="parsing",
                lease_token=lease_token,
                lease_expires_at=lease_until,
                heartbeat_at=ts,
                tries=cand.tries + 1,
                updated_at=ts,
            )
        )
        db.commit()
        if result.rowcount == 1:
            return db.get(Job, cid)
    return None


def renew_lease(db: Session, case_id: str, lease_token: str, now: Optional[datetime] = None) -> bool:
    """Extend the 15s lease if this worker still holds it and the case is not deleted."""
    settings = get_settings()
    ts = now or datetime.now(timezone.utc)
    case = db.get(Case, case_id)
    if case is None or case.deleted_at is not None:
        return False
    new_expiry = ts + timedelta(seconds=settings.job_lease_seconds)
    result = db.execute(
        update(Job)
        .where(
            Job.case_id == case_id,
            Job.state == "running",
            Job.lease_token == lease_token,
        )
        .values(lease_expires_at=new_expiry, heartbeat_at=ts, updated_at=ts)
    )
    db.commit()
    return result.rowcount == 1


def update_job_stage(db: Session, case_id: str, lease_token: str, stage: str, quality_json: Optional[dict] = None) -> bool:
    ts = datetime.now(timezone.utc)
    values: dict = {"stage": stage, "updated_at": ts}
    if quality_json is not None:
        values["quality_json"] = quality_json
    result = db.execute(
        update(Job)
        .where(Job.case_id == case_id, Job.state == "running", Job.lease_token == lease_token)
        .values(**values)
    )
    db.commit()
    return result.rowcount == 1


def publish_report_atomic(
    db: Session,
    case_id: str,
    lease_token: str,
    report_body: dict,
    classification: str,
    mode: str,
    versions: dict,
    quality_json: dict,
    evidence_records: list[Evidence],
    citation_records: list[Citation],
    stage_timings: dict,
    now: Optional[datetime] = None,
) -> bool:
    """Atomically store evidence, citations, report, and mark job completed iff lease is valid and case is not deleted."""
    ts = now or datetime.now(timezone.utc)

    # Always read fresh committed state from DB (heartbeat thread updates lease in another session)
    db.expire_all()
    case = db.get(Case, case_id)
    job = db.get(Job, case_id)
    if case is None or case.deleted_at is not None or job is None:
        return False
    if job.state != "running" or job.lease_token != lease_token:
        return False
    if job.lease_expires_at is not None and _utc(job.lease_expires_at) <= ts:
        return False
    if db.get(Report, case_id) is not None:
        # At most one published report per case
        return False

    try:
        # Clear any partial rows from a crashed prior attempt before inserting cleanly
        db.query(Citation).filter(Citation.case_id == case_id).delete()
        db.query(Evidence).filter(Evidence.case_id == case_id).delete()

        for ev in evidence_records:
            db.add(ev)
        db.flush()

        for cit in citation_records:
            db.add(cit)

        db.add(
            Report(
                case_id=case_id,
                classification=classification,
                mode=mode,
                body_json=report_body,
                versions_json=versions,
                created_at=ts,
            )
        )

        job.state = "completed"
        job.stage = "completed"
        job.lease_token = None
        job.lease_expires_at = None
        job.quality_json = quality_json
        job.stage_timings_json = stage_timings
        job.completed_at = ts
        job.updated_at = ts

        cleanup_raw_uploads_for_case(db, case_id, ts)
        db.commit()
        return True
    except Exception:
        db.rollback()
        raise


def fail_job_atomic(
    db: Session,
    case_id: str,
    lease_token: str,
    error_code: str,
    error_message: str,
    quality_json: Optional[dict] = None,
    now: Optional[datetime] = None,
) -> bool:
    """Mark job failed and clean up raw uploads iff this worker still holds the lease."""
    ts = now or datetime.now(timezone.utc)
    job = db.get(Job, case_id)
    if job is None or job.state != "running" or job.lease_token != lease_token:
        return False

    job.state = "failed"
    job.stage = "failed"
    job.lease_token = None
    job.lease_expires_at = None
    job.error_code = error_code[:64]
    job.error_message = error_message[:500]
    if quality_json is not None:
        job.quality_json = quality_json
    job.completed_at = ts
    job.updated_at = ts
    cleanup_raw_uploads_for_case(db, case_id, ts)
    db.commit()
    return True

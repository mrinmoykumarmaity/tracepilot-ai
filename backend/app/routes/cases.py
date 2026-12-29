"""Case lifecycle API routes under /api/v1/cases.

Implements:
- POST /cases (202 Accepted, multipart, sample_id or private uploads, Idempotency-Key with 409 conflict)
- GET /cases (owner-scoped cursor pagination + UTC filters)
- GET /cases/{id} (status, stage, quality counts, safe errors)
- GET /cases/{id}/report (JSON default or application/pdf content negotiation)
- GET /cases/{id}/evidence (filtered by evidence_id, from, to, cursor)
- POST /cases/{id}/questions (P1 cited case-specific Q&A)
- DELETE /cases/{id} (202 immediate revoke + scheduled purge within 15 min)
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, Request, Response, UploadFile, status
from fastapi.responses import JSONResponse
from sqlalchemy import and_, desc, or_, select
from sqlalchemy.orm import Session

from tracepilot_shared.constants import LIMITS
from tracepilot_shared.parser_log import LogValidationError, parse_utc_timestamp, validate_log_bytes_header
from tracepilot_shared.parser_pcap import PcapValidationError, validate_pcap_header
from tracepilot_shared.pdf_report import render_report_pdf
from tracepilot_shared.redaction import redact_text, safe_identifier
from tracepilot_shared.schemas import AnalyzeRequest, QuestionRequest, VerifiedReport

from app.config import get_settings
from app.demo_quota import apply_demo_quota, reserve_demo_ai_quota
from app.db import get_db
from app.models import Case, ChatMessageRecord, Evidence, Job, ProviderMetric, Report, Upload, User
from app.queue import count_active_cases_for_owner
from app.routes.samples import load_sample_manifest
from app.security import get_current_user
from app.storage import cleanup_raw_uploads_for_case, remove_private_object, store_private_bytes

router = APIRouter(prefix="/cases", tags=["cases"])


def _err(status_code: int, error_code: str, message: str, request: Request, details: Optional[dict] = None) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail={
            "error_code": error_code,
            "message": message,
            "request_id": getattr(request.state, "request_id", "unknown"),
            **({"details": details} if details else {}),
        },
    )


def _get_owned_case_or_404(db: Session, case_id: str, owner_id: str, request: Request) -> Case:
    case = db.scalar(
        select(Case).where(
            Case.id == case_id,
            Case.owner_id == owner_id,
            Case.deleted_at.is_(None),
        )
    )
    if case is None:
        raise _err(status.HTTP_404_NOT_FOUND, "CASE_NOT_FOUND", "Incident case not found.", request)
    return case


def _iso_utc(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _encode_cursor(created_at: datetime, case_id: str) -> str:
    raw = json.dumps({"ts": _iso_utc(created_at), "id": case_id}).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii")


def _decode_cursor(cursor: str) -> tuple[datetime, str]:
    try:
        payload = json.loads(base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8"))
        return parse_utc_timestamp(payload["ts"]), str(payload["id"])
    except Exception as exc:
        raise ValueError("Invalid pagination cursor") from exc


def _fingerprint(service: str, ws: str, we: str, sample_id: Optional[str], log_sha: str, pcap_sha: str) -> str:
    raw = f"{service}|{ws}|{we}|{sample_id or ''}|{log_sha}|{pcap_sha}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


@router.post("", status_code=status.HTTP_202_ACCEPTED)
async def create_case(
    request: Request,
    service: Optional[str] = Form(default=None),
    start: Optional[str] = Form(default=None),
    end: Optional[str] = Form(default=None),
    sample_id: Optional[str] = Form(default=None),
    include_pcap: bool = Form(default=True),
    ai_provider: Optional[str] = Form(default=None),
    log_file: Optional[UploadFile] = File(default=None),
    pcap_file: Optional[UploadFile] = File(default=None),
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    idem = idempotency_key.strip()[:128] if idempotency_key and idempotency_key.strip() else None

    is_sample = bool(sample_id and sample_id.strip())
    chosen_sample: Optional[dict] = None
    log_bytes: Optional[bytes] = None
    pcap_bytes: Optional[bytes] = None
    log_orig_name = "log.jsonl"
    pcap_orig_name = "capture.pcap"

    requested_provider = (ai_provider or settings.ai_provider or "auto").strip().lower()
    if requested_provider not in ("ollama", "groq", "auto", "compare", "disabled"):
        raise _err(status.HTTP_422_UNPROCESSABLE_ENTITY, "INVALID_AI_PROVIDER", "ai_provider must be one of: ollama, groq, auto, compare, disabled.", request)
    # Demo / sample-only mode: enforce server-side guest & global daily AI quotas (rules-only fallback when exhausted)
    if settings.upload_mode == "sample_only" or user.role == "guest":
        if not settings.ai_enabled:
            requested_provider = "disabled"
        else:
            requested_provider, _q_fb = apply_demo_quota(db, user.id, requested_provider)

    if is_sample and (log_file is not None or (pcap_file is not None and (pcap_file.filename or "").strip())):
        raise _err(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "MIXED_SAMPLE_AND_UPLOAD",
            "Cannot mix sample_id with uploaded files. Choose either a built-in sample or a private upload.",
            request,
        )

    if is_sample:
        sample_key = sample_id.strip().upper()
        for entry in load_sample_manifest():
            if entry["sample_id"].upper() == sample_key:
                chosen_sample = entry
                break
        if chosen_sample is None:
            raise _err(status.HTTP_422_UNPROCESSABLE_ENTITY, "UNKNOWN_SAMPLE", f"Sample '{sample_id}' does not exist.", request)

        samples_dir = Path(settings.samples_dir)
        log_path = samples_dir / chosen_sample["log_file"]
        if not log_path.exists():
            raise _err(status.HTTP_500_INTERNAL_SERVER_ERROR, "SAMPLE_FILE_MISSING", "Curated sample log file is unavailable.", request)
        log_bytes = log_path.read_bytes()
        log_orig_name = chosen_sample["log_file"]

        if include_pcap and chosen_sample.get("pcap_file"):
            pcap_path = samples_dir / chosen_sample["pcap_file"]
            if pcap_path.exists():
                pcap_bytes = pcap_path.read_bytes()
                pcap_orig_name = chosen_sample["pcap_file"]

        resolved_service = chosen_sample["service"]
        ws = parse_utc_timestamp(chosen_sample["window_start"])
        we = parse_utc_timestamp(chosen_sample["window_end"])
        sample_id_val = chosen_sample["sample_id"]
    else:
        # Private upload mode checks
        if settings.upload_mode == "sample_only":
            raise _err(status.HTTP_403_FORBIDDEN, "UPLOADS_DISABLED", "Private file uploads are disabled in sample-only demo mode.", request)
        if user.role == "guest":
            raise _err(status.HTTP_403_FORBIDDEN, "GUEST_SAMPLE_ONLY", "Guest sessions are restricted to curated sample cases. Sign in to upload private logs.", request)

        if not service or not start or not end:
            raise _err(status.HTTP_422_UNPROCESSABLE_ENTITY, "MISSING_FIELDS", "service, start, and end UTC timestamps are required.", request)
        resolved_service = safe_identifier(service)
        if not resolved_service:
            raise _err(status.HTTP_422_UNPROCESSABLE_ENTITY, "INVALID_SERVICE", "Service name is invalid.", request)
        try:
            ws = parse_utc_timestamp(start)
            we = parse_utc_timestamp(end)
        except ValueError as exc:
            raise _err(status.HTTP_422_UNPROCESSABLE_ENTITY, "INVALID_TIMESTAMP", str(exc), request)
        if we <= ws:
            raise _err(status.HTTP_422_UNPROCESSABLE_ENTITY, "INVALID_WINDOW", "Window end must be strictly after window start.", request)

        if log_file is None:
            raise _err(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "LOG_FILE_REQUIRED",
                "An application JSONL log is required. Packet captures alone cannot justify a failure diagnosis.",
                request,
            )

        log_orig_name = redact_text(log_file.filename or "upload.jsonl", 120)
        if not log_orig_name.lower().endswith((".jsonl", ".ndjson", ".log", ".txt")):
            raise _err(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "UNSUPPORTED_LOG_FORMAT", "Upload a UTF-8 JSON Lines (.jsonl) file.", request)

        log_bytes = await log_file.read(settings.max_log_bytes + 1)
        if len(log_bytes) > settings.max_log_bytes:
            raise _err(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "LOG_TOO_LARGE", "Application log exceeds the 10 MiB limit.", request)
        try:
            validate_log_bytes_header(log_bytes)
        except LogValidationError as exc:
            code = status.HTTP_413_REQUEST_ENTITY_TOO_LARGE if exc.error_code == "LOG_TOO_LARGE" else status.HTTP_415_UNSUPPORTED_MEDIA_TYPE
            raise _err(code, exc.error_code, exc.message, request)

        if pcap_file is not None and (pcap_file.filename or "").strip():
            pcap_orig_name = redact_text(pcap_file.filename or "capture.pcap", 120)
            if not pcap_orig_name.lower().endswith(".pcap"):
                raise _err(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "UNSUPPORTED_PCAP_FORMAT", "Only classic .pcap files are supported (PCAPNG and archives are rejected).", request)
            pcap_bytes = await pcap_file.read(settings.max_pcap_bytes + 1)
            if len(pcap_bytes) > settings.max_pcap_bytes:
                raise _err(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "PCAP_TOO_LARGE", "Packet capture exceeds the 25 MiB limit.", request)
            try:
                validate_pcap_header(pcap_bytes)
            except PcapValidationError as exc:
                raise _err(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, exc.error_code, exc.message, request)
        sample_id_val = None

    log_sha = hashlib.sha256(log_bytes).hexdigest()
    pcap_sha = hashlib.sha256(pcap_bytes).hexdigest() if pcap_bytes else ""
    fp = _fingerprint(resolved_service, _iso_utc(ws) or "", _iso_utc(we) or "", sample_id_val, log_sha, pcap_sha)

    # Owner-scoped Idempotency-Key handling
    if idem:
        existing = db.scalar(
            select(Case).where(Case.owner_id == user.id, Case.idem_key == idem)
        )
        if existing is not None:
            if existing.deleted_at is not None:
                raise _err(status.HTTP_409_CONFLICT, "IDEMPOTENCY_CONFLICT", "Idempotency-Key references a deleted case. Use a new key.", request)
            if existing.request_fingerprint != fp:
                raise _err(status.HTTP_409_CONFLICT, "IDEMPOTENCY_CONFLICT", "Idempotency-Key was already used with a different request payload.", request)
            job = db.get(Job, existing.id)
            return JSONResponse(
                status_code=status.HTTP_202_ACCEPTED,
                content={
                    "id": existing.id,
                    "state": job.state if job else "queued",
                    "status_url": f"/api/v1/cases/{existing.id}",
                    "idempotent_replay": True,
                },
            )

    # Enforce active case limit per owner (max 2)
    active_count = count_active_cases_for_owner(db, user.id)
    if active_count >= settings.max_active_cases_per_owner:
        raise _err(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "QUEUE_LIMIT_REACHED",
            f"You already have {active_count} active investigations. Wait for one to finish before starting another.",
            request,
        )

    # Stage private files before inserting case + job in one transaction
    staged_keys: list[str] = []
    now = datetime.now(timezone.utc)
    case_id = f"INC-{secrets.token_hex(4).upper()}"
    if is_sample and sample_id_val == "INC-042":
        case_id = f"INC-042-{secrets.token_hex(3).upper()}"

    try:
        log_key, log_digest = store_private_bytes(log_bytes, "jsonl")
        staged_keys.append(log_key)

        pcap_key: Optional[str] = None
        pcap_digest: Optional[str] = None
        if pcap_bytes:
            pcap_key, pcap_digest = store_private_bytes(pcap_bytes, "pcap")
            staged_keys.append(pcap_key)

        case = Case(
            id=case_id,
            owner_id=user.id,
            service=resolved_service,
            window_start=ws,
            window_end=we,
            is_sample=is_sample,
            sample_id=sample_id_val,
            idem_key=idem,
            request_fingerprint=fp,
            created_at=now,
            expires_at=now + timedelta(days=settings.case_retention_days),
        )
        db.add(case)

        job = Job(
            case_id=case_id,
            state="queued",
            stage="queued",
            tries=0,
            deadline_at=now + timedelta(seconds=settings.job_deadline_seconds),
            quality_json={"_requested_ai_provider": requested_provider},
            created_at=now,
            updated_at=now,
        )
        db.add(job)

        raw_expiry = now + timedelta(hours=settings.raw_retention_hours)
        db.add(
            Upload(
                id=f"up-{secrets.token_hex(8)}",
                case_id=case_id,
                kind="log",
                object_key=log_key,
                original_name=log_orig_name,
                bytes=len(log_bytes),
                sha256=log_digest,
                created_at=now,
                expires_at=raw_expiry,
            )
        )
        if pcap_key and pcap_bytes and pcap_digest:
            db.add(
                Upload(
                    id=f"up-{secrets.token_hex(8)}",
                    case_id=case_id,
                    kind="pcap",
                    object_key=pcap_key,
                    original_name=pcap_orig_name,
                    bytes=len(pcap_bytes),
                    sha256=pcap_digest,
                    created_at=now,
                    expires_at=raw_expiry,
                )
            )
        db.commit()
    except Exception:
        db.rollback()
        for key in staged_keys:
            remove_private_object(key)
        raise

    return {
        "id": case_id,
        "state": "queued",
        "status_url": f"/api/v1/cases/{case_id}",
        "is_sample": is_sample,
        "sample_id": sample_id_val,
    }


@router.get("")
def list_cases(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: Optional[str] = Query(default=None),
    from_ts: Optional[str] = Query(default=None, alias="from"),
    to_ts: Optional[str] = Query(default=None, alias="to"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conditions = [Case.owner_id == user.id, Case.deleted_at.is_(None)]

    if from_ts:
        try:
            conditions.append(Case.window_end > parse_utc_timestamp(from_ts))
        except ValueError:
            raise _err(status.HTTP_422_UNPROCESSABLE_ENTITY, "INVALID_FILTER", "Invalid 'from' UTC timestamp.", request)
    if to_ts:
        try:
            conditions.append(Case.window_start < parse_utc_timestamp(to_ts))
        except ValueError:
            raise _err(status.HTTP_422_UNPROCESSABLE_ENTITY, "INVALID_FILTER", "Invalid 'to' UTC timestamp.", request)

    if cursor:
        try:
            c_ts, c_id = _decode_cursor(cursor)
            conditions.append(
                or_(
                    Case.created_at < c_ts,
                    and_(Case.created_at == c_ts, Case.id < c_id),
                )
            )
        except ValueError:
            raise _err(status.HTTP_422_UNPROCESSABLE_ENTITY, "INVALID_CURSOR", "Pagination cursor is invalid.", request)

    stmt = (
        select(Case)
        .where(*conditions)
        .order_by(desc(Case.created_at), desc(Case.id))
        .limit(limit + 1)
    )
    rows = db.scalars(stmt).all()
    has_more = len(rows) > limit
    page = rows[:limit]

    items = []
    for c in page:
        job = db.get(Job, c.id)
        rep = db.get(Report, c.id)
        body = rep.body_json if rep else {}
        items.append(
            {
                "id": c.id,
                "service": c.service,
                "window_start": _iso_utc(c.window_start),
                "window_end": _iso_utc(c.window_end),
                "is_sample": c.is_sample,
                "sample_id": c.sample_id,
                "state": job.state if job else "queued",
                "stage": job.stage if job else "queued",
                "classification": rep.classification if rep else None,
                "mode": rep.mode if rep else None,
                "attempts": body.get("attempts"),
                "failures": body.get("failures"),
                "failure_rate_pct": body.get("failure_rate_pct"),
                "created_at": _iso_utc(c.created_at),
                "error_message": job.error_message if job and job.state == "failed" else None,
            }
        )

    next_cursor = _encode_cursor(page[-1].created_at, page[-1].id) if has_more and page else None
    return {"items": items, "next_cursor": next_cursor}


@router.get("/{case_id}")
def get_case_status(
    case_id: str,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    case = _get_owned_case_or_404(db, case_id, user.id, request)
    job = db.get(Job, case.id)
    rep = db.get(Report, case.id)

    return {
        "id": case.id,
        "service": case.service,
        "window_start": _iso_utc(case.window_start),
        "window_end": _iso_utc(case.window_end),
        "is_sample": case.is_sample,
        "sample_id": case.sample_id,
        "state": job.state if job else "queued",
        "stage": job.stage if job else "queued",
        "tries": job.tries if job else 0,
        "quality": job.quality_json if job else None,
        "stage_timings_ms": job.stage_timings_json if job else None,
        "error_code": job.error_code if job and job.state == "failed" else None,
        "error_message": job.error_message if job and job.state == "failed" else None,
        "report_ready": rep is not None,
        "classification": rep.classification if rep else None,
        "mode": rep.mode if rep else None,
        "created_at": _iso_utc(case.created_at),
        "completed_at": _iso_utc(job.completed_at) if job else None,
    }


@router.get("/{case_id}/report")
def get_case_report(
    case_id: str,
    request: Request,
    accept: Optional[str] = Header(default="application/json"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    case = _get_owned_case_or_404(db, case_id, user.id, request)
    rep = db.get(Report, case.id)
    if rep is None:
        job = db.get(Job, case.id)
        if job and job.state == "failed":
            raise _err(status.HTTP_409_CONFLICT, "CASE_FAILED", job.error_message or "Investigation failed; no report was published.", request)
        raise _err(status.HTTP_409_CONFLICT, "REPORT_NOT_READY", "Report is still being processed.", request)

    if accept and "application/pdf" in accept.lower():
        verified = VerifiedReport.model_validate(rep.body_json)
        pdf_bytes = render_report_pdf(verified)
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="tracepilot-{case.id}.pdf"',
                "X-Content-Type-Options": "nosniff",
            },
        )

    return rep.body_json


@router.get("/{case_id}/evidence")
def get_case_evidence(
    case_id: str,
    request: Request,
    evidence_id: Optional[str] = Query(default=None),
    from_ts: Optional[str] = Query(default=None, alias="from"),
    to_ts: Optional[str] = Query(default=None, alias="to"),
    kind: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    cursor: Optional[str] = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    case = _get_owned_case_or_404(db, case_id, user.id, request)

    conditions = [Evidence.case_id == case.id]
    if evidence_id:
        conditions.append(Evidence.ref == evidence_id.strip())
    if kind:
        conditions.append(Evidence.kind == kind.strip())
    if from_ts:
        try:
            conditions.append(Evidence.event_ts >= parse_utc_timestamp(from_ts))
        except ValueError:
            raise _err(status.HTTP_422_UNPROCESSABLE_ENTITY, "INVALID_FILTER", "Invalid 'from' UTC timestamp.", request)
    if to_ts:
        try:
            conditions.append(Evidence.event_ts < parse_utc_timestamp(to_ts))
        except ValueError:
            raise _err(status.HTTP_422_UNPROCESSABLE_ENTITY, "INVALID_FILTER", "Invalid 'to' UTC timestamp.", request)
    if cursor:
        conditions.append(Evidence.ref > cursor.strip())

    stmt = (
        select(Evidence)
        .where(*conditions)
        .order_by(Evidence.ref.asc())
        .limit(limit + 1)
    )
    rows = db.scalars(stmt).all()
    has_more = len(rows) > limit
    page = rows[:limit]

    items = [
        {
            "ref": r.ref,
            "kind": r.kind,
            "title": r.title,
            "summary": r.summary,
            "locator": r.locator_json,
            "event_ts": _iso_utc(r.event_ts),
            "safe_facts": r.safe_facts_json,
        }
        for r in page
    ]
    next_cursor = page[-1].ref if has_more and page else None
    return {"case_id": case.id, "items": items, "next_cursor": next_cursor}


@router.delete("/{case_id}", status_code=status.HTTP_202_ACCEPTED)
def delete_case(
    case_id: str,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    case = _get_owned_case_or_404(db, case_id, user.id, request)
    now = datetime.now(timezone.utc)
    case.deleted_at = now
    case.purge_after = now + timedelta(minutes=get_settings().delete_purge_minutes)
    # Invalidate active worker lease so late worker cannot publish or restore
    job = db.get(Job, case.id)
    if job and job.state in ("queued", "running"):
        job.state = "failed"
        job.stage = "failed"
        job.lease_token = None
        job.lease_expires_at = None
        job.error_code = "CASE_DELETED"
        job.error_message = "Case was deleted by owner."
        job.completed_at = now
    cleanup_raw_uploads_for_case(db, case.id, now)
    db.commit()
    return {
        "id": case.id,
        "status": "deletion_scheduled",
        "purge_after": _iso_utc(case.purge_after),
    }


@router.post("/{case_id}/analyze")
def reanalyze_case_with_ai(
    case_id: str,
    payload: AnalyzeRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Run hybrid LangGraph AI explanation (Ollama / Groq / Auto / Compare Both) on an existing completed report.

    Preserves deterministic counts, classification, timeline, and evidence refs unchanged.
    Private uploaded cases are strictly blocked from Groq and routed locally to Ollama.
    """
    case = _get_owned_case_or_404(db, case_id, user.id, request)
    rep = db.get(Report, case.id)
    if rep is None:
        raise _err(status.HTTP_409_CONFLICT, "REPORT_NOT_READY", "Wait for the investigation to complete before re-running AI analysis.", request)

    import sys
    wpath = str(Path(__file__).resolve().parents[3] / "worker")
    if wpath not in sys.path:
        sys.path.insert(0, wpath)

    from tracepilot_shared.constants import INDEX_VERSION, PROMPT_VERSION, RULES_VERSION, RUNBOOK_ACTIVE_VERSION
    from tracepilot_shared.schemas import RAGContextSummary, ReportVersions
    from app_worker.agents import run_multi_agent_workflow
    from app_worker.rag import retrieve_runbook_sections

    settings = get_settings()
    current = VerifiedReport.model_validate(rep.body_json)
    manifest_ids = {s["sample_id"].upper() for s in load_sample_manifest()}
    verified_builtin = bool(case.is_sample and case.sample_id and case.sample_id.upper() in manifest_ids)

    retrieved_guides, retrieval_src = retrieve_runbook_sections(
        db=db,
        failure_class=current.classification,
        query_text=f"{current.classification} {current.finding}",
        top_k=3,
    )
    embed_backend = retrieved_guides[0].get("embedding_backend") if retrieved_guides else None

    permitted_facts = {
        "case_id": current.case_id,
        "service": current.service,
        "window_start": current.window_start,
        "window_end": current.window_end,
        "attempts": current.attempts,
        "failures": current.failures,
        "successes": current.successes,
        "failure_rate_pct": current.failure_rate_pct,
        "classification": current.classification,
        "first_affected_minute": current.first_affected_minute,
    }

    with reserve_demo_ai_quota(db, user.id, payload.provider) as (eff_provider, quota_fb):
        wf_out = run_multi_agent_workflow(
            case_id=current.case_id,
            service=current.service,
            classification=current.classification,
            is_sample=case.is_sample,
            verified_builtin_sample=verified_builtin,
            requested_provider=eff_provider,
            permitted_facts=permitted_facts,
            evidence_items=current.evidence,
            retrieved_guides=retrieved_guides,
            rag_source=retrieval_src,
            rules_finding=current.finding,
            rules_actions=current.actions,
            rules_limitations=current.limitations,
            input_quality_dict=current.input_quality.model_dump(),
            ai_enabled=bool(settings.ai_enabled and eff_provider != "disabled"),
            budget_seconds=18.0,
        )
    if quota_fb and not wf_out.get("fallback_reason"):
        wf_out["fallback_reason"] = quota_fb

    updated_versions = ReportVersions(
        rules_version=RULES_VERSION,
        prompt_version=PROMPT_VERSION,
        index_version=f"{INDEX_VERSION}:{retrieval_src}",
        runbook_version=RUNBOOK_ACTIVE_VERSION,
        ai_provider=wf_out["ai_provider"],
        ai_model=wf_out["ai_model"],
        requested_provider=payload.provider,
    )
    rag_ctx = wf_out.get("rag_context") or RAGContextSummary(
        source=retrieval_src,
        embedding_backend=embed_backend,
        matched_refs=[
            {"guide_ref": g["guide_ref"], "heading": g["heading"], "similarity": g.get("similarity")}
            for g in retrieved_guides
        ],
    )

    updated_report = current.model_copy(
        update={
            "mode": wf_out["mode"],
            "requested_provider": payload.provider,
            "fallback_reason": wf_out["fallback_reason"],
            "finding": wf_out["finding"],
            "root_cause_explanation": wf_out["root_cause_explanation"],
            "limitations": wf_out["limitations"],
            "ai_usage": wf_out["ai_usage"],
            "ai_latency_ms": wf_out["ai_latency_ms"],
            "ai_runs": wf_out["ai_runs"],
            "dual_router": wf_out.get("dual_router"),
            "agent_trace": wf_out.get("agent_trace", []),
            "rag_context": rag_ctx,
            "versions": updated_versions,
        }
    )

    rep.mode = updated_report.mode
    rep.body_json = updated_report.model_dump()
    rep.versions_json = updated_versions.model_dump()
    for run in wf_out.get("ai_runs", []):
        db.add(
            ProviderMetric(
                id=f"pm-{secrets.token_hex(8)}",
                case_id=case.id,
                operation="reanalyze",
                provider=run.provider,
                model=run.model,
                mode=run.mode,
                verified=run.verified,
                is_sample=case.is_sample,
                latency_ms=run.latency_ms,
                prompt_tokens=run.usage.prompt_tokens if run.usage else None,
                completion_tokens=run.usage.completion_tokens if run.usage else None,
                total_tokens=run.usage.total_tokens if run.usage else None,
                fallback_reason=run.fallback_reason,
            )
        )
    db.commit()
    return updated_report.model_dump()


@router.get("/{case_id}/messages")
def list_case_messages(
    case_id: str,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return persisted incident-specific chatbot history (owner-isolated)."""
    case = _get_owned_case_or_404(db, case_id, user.id, request)
    rows = db.scalars(
        select(ChatMessageRecord)
        .where(ChatMessageRecord.case_id == case.id)
        .order_by(ChatMessageRecord.created_at.asc())
    ).all()
    return {
        "case_id": case.id,
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "provider": m.provider,
                "model": m.model,
                "mode": m.mode,
                "in_scope": m.in_scope,
                "scope_warning": m.scope_warning,
                "cited_evidence_ids": m.cited_evidence_json or [],
                "cited_guide_refs": m.cited_guides_json or [],
                "variants": m.variants_json or [],
                "rag_source": m.rag_source,
                "latency_ms": m.latency_ms,
                "usage": m.usage_json,
                "fallback_reason": m.fallback_reason,
                "created_at": _iso_utc(m.created_at),
            }
            for m in rows
        ],
    }


@router.post("/{case_id}/questions")
def ask_case_question(
    case_id: str,
    payload: QuestionRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """P1: Cited incident-specific hybrid AI chatbot with persistent DB history & metrics."""
    case = _get_owned_case_or_404(db, case_id, user.id, request)
    rep = db.get(Report, case.id)
    if rep is None:
        raise _err(status.HTTP_409_CONFLICT, "REPORT_NOT_READY", "Wait for the investigation report to complete before asking follow-up questions.", request)

    import sys
    wpath = str(Path(__file__).resolve().parents[3] / "worker")
    if wpath not in sys.path:
        sys.path.insert(0, wpath)
    from app_worker.qa import answer_case_question  # type: ignore

    verified = VerifiedReport.model_validate(rep.body_json)
    # Persist user message securely (redacted)
    now_u = datetime.now(timezone.utc)
    db.add(
        ChatMessageRecord(
            id=f"cm-{secrets.token_hex(8)}",
            case_id=case.id,
            role="user",
            content=redact_text(payload.question, 500),
            created_at=now_u,
        )
    )
    db.commit()

    with reserve_demo_ai_quota(db, user.id, payload.provider or "auto") as (eff_chat_provider, chat_quota_fb):
        res = answer_case_question(
            report=verified,
            question=payload.question,
            requested_provider=eff_chat_provider,
            history=payload.history,
            db=db,
        )
    if chat_quota_fb and not res.fallback_reason:
        res.fallback_reason = chat_quota_fb

    now_a = datetime.now(timezone.utc)
    db.add(
        ChatMessageRecord(
            id=f"cm-{secrets.token_hex(8)}",
            case_id=case.id,
            role="assistant",
            content=res.answer,
            provider=res.provider,
            model=res.model,
            mode=res.mode,
            in_scope=res.in_scope,
            scope_warning=res.scope_warning,
            cited_evidence_json=res.cited_evidence_ids,
            cited_guides_json=res.cited_guide_refs,
            variants_json=[v.model_dump() for v in res.variants],
            rag_source=res.rag_source,
            latency_ms=res.latency_ms,
            usage_json=res.usage.model_dump() if res.usage else None,
            fallback_reason=res.fallback_reason,
            created_at=now_a,
        )
    )
    if res.variants:
        for v in res.variants:
            if v.provider in ("ollama", "groq", "rules_only"):
                db.add(
                    ProviderMetric(
                        id=f"pm-{secrets.token_hex(8)}",
                        case_id=case.id,
                        operation="chatbot",
                        provider=v.provider,
                        model=v.model,
                        mode=v.mode,
                        verified=res.in_scope,
                        is_sample=case.is_sample,
                        latency_ms=v.latency_ms,
                        prompt_tokens=v.usage.prompt_tokens if v.usage else None,
                        completion_tokens=v.usage.completion_tokens if v.usage else None,
                        total_tokens=v.usage.total_tokens if v.usage else None,
                        fallback_reason=v.fallback_reason,
                    )
                )
    elif res.provider in ("ollama", "groq", "rules_only"):
        db.add(
            ProviderMetric(
                id=f"pm-{secrets.token_hex(8)}",
                case_id=case.id,
                operation="chatbot",
                provider=res.provider,
                model=res.model,
                mode=res.mode,
                verified=res.in_scope,
                is_sample=case.is_sample,
                latency_ms=res.latency_ms,
                prompt_tokens=res.usage.prompt_tokens if res.usage else None,
                completion_tokens=res.usage.completion_tokens if res.usage else None,
                total_tokens=res.usage.total_tokens if res.usage else None,
                fallback_reason=res.fallback_reason,
            )
        )
    db.commit()
    return res

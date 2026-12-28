"""End-to-end TracePilot worker pipeline: parse -> classify -> anomaly -> retrieve -> explain -> verify -> atomic publish."""

from __future__ import annotations

import logging
import secrets
import time
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from tracepilot_shared.anomaly import detect_timeline_anomalies
from tracepilot_shared.classifier import classify_incident
from tracepilot_shared.constants import INDEX_VERSION, PROMPT_VERSION, RULES_VERSION, RUNBOOK_ACTIVE_VERSION
from tracepilot_shared.parser_log import LogValidationError, parse_jsonl_file
from tracepilot_shared.parser_pcap import PcapValidationError, parse_classic_pcap
from tracepilot_shared.schemas import RAGContextSummary, ReportVersions, VerifiedReport

from app.config import get_settings
from app.models import Case, Citation, Evidence, Job, ProviderMetric, Upload
from app.queue import fail_job_atomic, publish_report_atomic, update_job_stage
from app.routes.samples import load_sample_manifest
from app.storage import safe_resolve_object_key
from app_worker.agents import run_multi_agent_workflow
from app_worker.rag import retrieve_runbook_sections

logger = logging.getLogger("tracepilot.pipeline")


def _utc_iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def process_claimed_job(db: Session, case_id: str, lease_token: str) -> bool:
    """Process one claimed job through the full deterministic + optional AI workflow."""
    settings = get_settings()
    timings: dict[str, float] = {}

    case = db.get(Case, case_id)
    if case is None or case.deleted_at is not None:
        return False

    job_row = db.get(Job, case_id)
    requested_provider = settings.ai_provider or "auto"
    if job_row and isinstance(job_row.quality_json, dict) and job_row.quality_json.get("_requested_ai_provider"):
        requested_provider = str(job_row.quality_json["_requested_ai_provider"]).lower()

    uploads = db.scalars(
        select(Upload).where(Upload.case_id == case_id, Upload.deleted_at.is_(None))
    ).all()
    log_upload = next((u for u in uploads if u.kind == "log"), None)
    pcap_upload = next((u for u in uploads if u.kind == "pcap"), None)

    if log_upload is None:
        fail_job_atomic(db, case_id, lease_token, "LOG_MISSING", "Application log upload record was missing.")
        return False

    try:
        # Stage 1: Parsing (log + optional classic PCAP metadata)
        t0 = time.perf_counter()
        update_job_stage(db, case_id, lease_token, "parsing")
        log_path = safe_resolve_object_key(log_upload.object_key)
        parsed_log = parse_jsonl_file(
            log_path,
            window_start=case.window_start,
            window_end=case.window_end,
            expected_service=case.service,
        )

        parsed_pcap = None
        if pcap_upload is not None:
            pcap_path = safe_resolve_object_key(pcap_upload.object_key)
            parsed_pcap = parse_classic_pcap(pcap_path, peer_registry=parsed_log.peer_registry)
        timings["parsing_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)

        # Stage 2: Deterministic classification & evidence construction
        t1 = time.perf_counter()
        mid_quality = parsed_log.quality.model_dump()
        mid_quality["_requested_ai_provider"] = requested_provider
        update_job_stage(db, case_id, lease_token, "classification", mid_quality)
        cls_result = classify_incident(
            parsed_log=parsed_log,
            window_start=case.window_start,
            window_end=case.window_end,
            pcap=parsed_pcap,
        )

        # P1 Isolation Forest anomaly highlights (isolated from classifier; no baseline => "Baseline unavailable")
        updated_timeline, anomaly_summary = detect_timeline_anomalies(cls_result["timeline"], baseline_windows=None)
        cls_result["timeline"] = updated_timeline
        timings["classification_ms"] = round((time.perf_counter() - t1) * 1000.0, 2)

        # Stage 3: Runbook retrieval (Chroma vector search or exact-class approved lookup)
        t2 = time.perf_counter()
        update_job_stage(db, case_id, lease_token, "retrieval")
        retrieved_guides, retrieval_src = retrieve_runbook_sections(
            db=db,
            failure_class=cls_result["classification"],
            query_text=f"{cls_result['classification']} {cls_result['finding']}",
            top_k=3,
        )

        actions = cls_result["actions"]
        # If no approved guide matched for a known failure class, omit advice and ask for missing info
        if cls_result["classification"] not in ("healthy", "inconclusive") and not retrieved_guides:
            actions = []
            cls_result["limitations"].append("No reviewed runbook section matched; request additional diagnostic logs.")
        timings["retrieval_ms"] = round((time.perf_counter() - t2) * 1000.0, 2)

        # Stage 4: Optional LangGraph AI explanation + strict verification
        t3 = time.perf_counter()
        update_job_stage(db, case_id, lease_token, "explanation")
        permitted_facts = {
            "case_id": case.id,
            "service": case.service,
            "window_start": _utc_iso(case.window_start),
            "window_end": _utc_iso(case.window_end),
            "attempts": cls_result["attempts"],
            "failures": cls_result["failures"],
            "successes": cls_result["successes"],
            "failure_rate_pct": cls_result["failure_rate_pct"],
            "classification": cls_result["classification"],
            "first_affected_minute": cls_result["first_affected_minute"],
        }

        ai_enabled = bool(settings.ai_enabled and requested_provider != "disabled")
        # Derive Source.BUILTIN_SAMPLE strictly from server-owned DB record matching bundled manifest
        manifest_ids = {s["sample_id"].upper() for s in load_sample_manifest()}
        verified_builtin = bool(case.is_sample and case.sample_id and case.sample_id.upper() in manifest_ids)

        wf_out = run_multi_agent_workflow(
            case_id=case.id,
            service=case.service,
            classification=cls_result["classification"],
            is_sample=case.is_sample,
            verified_builtin_sample=verified_builtin,
            requested_provider=requested_provider,
            permitted_facts=permitted_facts,
            evidence_items=cls_result["evidence"],
            retrieved_guides=retrieved_guides,
            rag_source=retrieval_src,
            rules_finding=cls_result["finding"],
            rules_actions=actions,
            rules_limitations=cls_result["limitations"],
            input_quality_dict=cls_result["input_quality"].model_dump(),
            ai_enabled=ai_enabled,
            budget_seconds=18.0,
        )
        timings["explanation_ms"] = round((time.perf_counter() - t3) * 1000.0, 2)

        rag_ctx = wf_out.get("rag_context") or RAGContextSummary(
            source=retrieval_src,
            embedding_backend=(retrieved_guides[0].get("embedding_backend") if retrieved_guides else None),
            matched_refs=[
                {"guide_ref": g["guide_ref"], "heading": g["heading"], "similarity": g.get("similarity")}
                for g in retrieved_guides
            ],
        )

        # Stage 5: Assemble VerifiedReport and atomic DB publish
        update_job_stage(db, case_id, lease_token, "verification")
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        ws_iso = _utc_iso(case.window_start)
        we_iso = _utc_iso(case.window_end)

        versions = ReportVersions(
            rules_version=RULES_VERSION,
            prompt_version=PROMPT_VERSION,
            index_version=f"{INDEX_VERSION}:{retrieval_src}",
            runbook_version=RUNBOOK_ACTIVE_VERSION,
            ai_provider=wf_out["ai_provider"],
            ai_model=wf_out["ai_model"],
            requested_provider=requested_provider,
        )

        report_obj = VerifiedReport(
            case_id=case.id,
            service=case.service,
            is_sample=case.is_sample,
            sample_id=case.sample_id,
            window_start=ws_iso,
            window_end=we_iso,
            classification=cls_result["classification"],
            classification_label=cls_result["classification_label"],
            mode=wf_out["mode"],
            requested_provider=requested_provider,
            fallback_reason=wf_out["fallback_reason"],
            attempts=cls_result["attempts"],
            failures=cls_result["failures"],
            successes=cls_result["successes"],
            failure_rate_pct=cls_result["failure_rate_pct"],
            first_affected_minute=cls_result["first_affected_minute"],
            finding=wf_out["finding"],
            root_cause_explanation=wf_out["root_cause_explanation"],
            competing_signals=cls_result["competing_signals"],
            missing_evidence_request=cls_result["missing_evidence_request"],
            evidence=cls_result["evidence"],
            timeline=cls_result["timeline"],
            actions=wf_out["actions"],
            limitations=wf_out["limitations"],
            input_quality=cls_result["input_quality"],
            anomaly_summary=anomaly_summary,
            ai_usage=wf_out["ai_usage"],
            ai_latency_ms=wf_out["ai_latency_ms"],
            ai_runs=wf_out["ai_runs"],
            dual_router=wf_out.get("dual_router"),
            agent_trace=wf_out.get("agent_trace", []),
            rag_context=rag_ctx,
            versions=versions,
            created_at=now_iso,
        )

        # Persist Evidence rows (E01, E02, E03 + redacted attempt rows for interactive timeline filtering)
        evidence_records: list[Evidence] = []
        for ev in report_obj.evidence:
            up_id = pcap_upload.id if (ev.upload_kind == "pcap" and pcap_upload) else log_upload.id
            ev_ts = None
            if ev.event_ts:
                ev_ts = datetime.fromisoformat(ev.event_ts.replace("Z", "+00:00"))
            evidence_records.append(
                Evidence(
                    case_id=case.id,
                    ref=ev.ref,
                    upload_id=up_id,
                    kind=ev.kind,
                    title=ev.title,
                    summary=ev.summary,
                    locator_json=ev.locator,
                    event_ts=ev_ts,
                    safe_facts_json=ev.safe_facts,
                )
            )

        # Store up to 500 redacted attempt rows as queryable `attempt_row` records for minute-click filtering
        for att in parsed_log.attempts[:500]:
            ref = f"L-{att.line_number:05d}"
            ev_ts_iso = att.ts.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            parts = [f"Attempt {att.attempt_id}"]
            if att.status is not None:
                parts.append(f"HTTP {att.status}")
            if att.error_code:
                parts.append(att.error_code)
            if att.retry_after_s is not None:
                parts.append(f"Retry-After {att.retry_after_s}s")
            evidence_records.append(
                Evidence(
                    case_id=case.id,
                    ref=ref,
                    upload_id=log_upload.id,
                    kind="attempt_row",
                    title=f"Line {att.line_number} · {att.attempt_id}",
                    summary=" · ".join(parts),
                    locator_json={"line_number": att.line_number, "attempt_id": att.attempt_id},
                    event_ts=att.ts,
                    safe_facts_json={
                        "line_number": att.line_number,
                        "ts": ev_ts_iso,
                        "service": att.service,
                        "attempt_id": att.attempt_id,
                        "status": att.status,
                        "error_code": att.error_code,
                        "latency_ms": att.latency_ms,
                        "retry_after_s": att.retry_after_s,
                        "peer_alias": att.peer_alias,
                        "dependency": att.dependency,
                        "classification": att.classification,
                        "is_failure": att.is_failure,
                    },
                )
            )

        # Persist Citations (each row targets EXACTLY one evidence_ref OR one guide_ref)
        citation_records: list[Citation] = []
        ordinal = 1
        for ev in report_obj.evidence:
            citation_records.append(
                Citation(case_id=case.id, ordinal=ordinal, evidence_ref=ev.ref, guide_ref=None, claim_id="finding")
            )
            ordinal += 1
        for act in report_obj.actions:
            citation_records.append(
                Citation(case_id=case.id, ordinal=ordinal, evidence_ref=None, guide_ref=act.guide_ref, claim_id=f"action:{act.code}")
            )
            ordinal += 1

        update_job_stage(db, case_id, lease_token, "publishing")
        published = publish_report_atomic(
            db=db,
            case_id=case.id,
            lease_token=lease_token,
            report_body=report_obj.model_dump(),
            classification=report_obj.classification,
            mode=report_obj.mode,
            versions=versions.model_dump(),
            quality_json=report_obj.input_quality.model_dump(),
            evidence_records=evidence_records,
            citation_records=citation_records,
            stage_timings=timings,
        )
        if not published:
            logger.info("case_id=%s publish skipped (lease lost or case deleted).", case_id)
            return False

        # Persist provider performance telemetry (no secrets or raw payloads)
        for run in wf_out.get("ai_runs", []):
            db.add(
                ProviderMetric(
                    id=f"pm-{secrets.token_hex(8)}",
                    case_id=case.id,
                    operation="report",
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
        if wf_out.get("ai_runs"):
            db.commit()

        logger.info(
            "case_id=%s state=completed class=%s mode=%s attempts=%d failures=%d timings=%s",
            case_id,
            report_obj.classification,
            report_obj.mode,
            report_obj.attempts,
            report_obj.failures,
            timings,
        )
        return True

    except (LogValidationError, PcapValidationError) as exc:
        logger.warning("case_id=%s validation_error=%s", case_id, exc.error_code)
        fail_job_atomic(db, case_id, lease_token, exc.error_code, exc.message)
        return False
    except Exception as exc:
        logger.exception("case_id=%s unexpected_error=%s", case_id, type(exc).__name__)
        fail_job_atomic(db, case_id, lease_token, "WORKER_ERROR", f"Unexpected processing failure: {type(exc).__name__}")
        return False

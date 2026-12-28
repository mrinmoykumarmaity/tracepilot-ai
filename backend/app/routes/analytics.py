"""Phase 4 Analytics, Anomaly Detection, Model Registry, Evaluation & Historical Comparison REST API."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import AnomalyFeature, AnomalyResult, Case, EvaluationRun, Job, MLModelVersion, ProviderMetric, Report, User
from app.security import get_current_user

router = APIRouter(prefix="/analytics", tags=["analytics"])

PROJECT_ROOT = Path(__file__).resolve().parents[3]
EVAL_RESULTS_FILE = PROJECT_ROOT / "evaluation" / "results.json"
ANOMALY_EVAL_FILE = PROJECT_ROOT / "evaluation" / "anomaly_results.json"


def _parse_iso_opt(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail={"error_code": "INVALID_DATE", "message": f"Invalid ISO timestamp: {value}"},
        ) from exc


def _utc_cmp(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _owner_cases_bundle(
    db: Session,
    user_id: str,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    service: Optional[str] = None,
    severity: Optional[str] = None,
    classification: Optional[str] = None,
) -> list[tuple[Case, Optional[Job], Optional[Report], Optional[AnomalyResult]]]:
    """Fetch owner-isolated cases joined in bulk (zero N+1 queries) and apply filters cleanly."""
    dt_from = _parse_iso_opt(date_from)
    dt_to = _parse_iso_opt(date_to)

    stmt = (
        select(Case, Job, Report, AnomalyResult)
        .outerjoin(Job, Job.case_id == Case.id)
        .outerjoin(Report, Report.case_id == Case.id)
        .outerjoin(AnomalyResult, AnomalyResult.case_id == Case.id)
        .where(Case.owner_id == user_id, Case.deleted_at.is_(None))
        .order_by(Case.created_at.desc())
    )
    if service and service.strip():
        stmt = stmt.where(Case.service == service.strip())
    if classification and classification.strip():
        stmt = stmt.where(Report.classification == classification.strip())

    rows = db.execute(stmt).all()
    out = []
    sev_filter = severity.strip().lower() if (severity and severity.strip()) else None
    for c, j, r, a in rows:
        created = _utc_cmp(c.created_at)
        if dt_from and created and created < dt_from:
            continue
        if dt_to and created and created > dt_to:
            continue
        if sev_filter:
            actual_sev = "normal"
            if a is not None and a.severity:
                actual_sev = a.severity.lower()
            elif a is None and r is not None and isinstance(r.body_json, dict):
                asum = r.body_json.get("anomaly_summary") or {}
                if asum.get("severity"):
                    actual_sev = str(asum["severity"]).lower()
            if actual_sev != sev_filter:
                continue
        out.append((c, j, r, a))
    return out


def _job_duration_ms(job: Optional[Job]) -> Optional[float]:
    if not job or not isinstance(job.stage_timings_json, dict):
        return None
    total = 0.0
    found = False
    for v in job.stage_timings_json.values():
        if isinstance(v, (int, float)):
            total += float(v)
            found = True
    return round(total, 2) if found else None


@router.get("/overview")
def analytics_overview(
    date_from: Optional[str] = Query(default=None, alias="from"),
    date_to: Optional[str] = Query(default=None, alias="to"),
    service: Optional[str] = Query(default=None),
    severity: Optional[str] = Query(default=None),
    classification: Optional[str] = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Owner-scoped investigation & anomaly KPI overview, distributions, and service heatmap."""
    rows = _owner_cases_bundle(db, user.id, date_from, date_to, service, severity, classification)

    total_investigations = len(rows)
    completed_count = 0
    total_anomalies = 0
    cases_with_anomalies = 0
    total_attempts = 0
    total_failures = 0
    durations: list[float] = []
    severity_counts: dict[str, int] = {"Critical": 0, "High": 0, "Medium": 0, "Low": 0, "Normal": 0}
    root_cause_counts: dict[str, int] = defaultdict(int)
    heatmap: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    services_seen: set[str] = set()
    classes_seen: set[str] = set()

    for c, j, r, a in rows:
        services_seen.add(c.service)
        if j and j.state == "completed":
            completed_count += 1
        d = _job_duration_ms(j)
        if d is not None:
            durations.append(d)

        cls_name = r.classification if r else "pending"
        root_cause_counts[cls_name] += 1
        classes_seen.add(cls_name)
        heatmap[c.service][cls_name] += 1

        if r and isinstance(r.body_json, dict):
            total_attempts += int(r.body_json.get("attempts") or 0)
            total_failures += int(r.body_json.get("failures") or 0)

        if a and a.available:
            cnt = int(a.anomaly_count or 0)
            total_anomalies += cnt
            if cnt > 0:
                cases_with_anomalies += 1
            sev_key = a.severity if a.severity in severity_counts else "Normal"
            severity_counts[sev_key] += 1
        elif r:
            # Legacy Phase 3 reports without anomaly_results row
            sev_key = "Normal"
            if isinstance(r.body_json, dict):
                asum = r.body_json.get("anomaly_summary") or {}
                if asum.get("severity") in severity_counts:
                    sev_key = asum["severity"]
                total_anomalies += int(asum.get("anomaly_count") or 0)
            severity_counts[sev_key] += 1

    success_count = max(0, total_attempts - total_failures)
    failure_rate_pct = round((total_failures / max(1, total_attempts)) * 100.0, 2) if total_attempts else 0.0
    success_rate_pct = round((success_count / max(1, total_attempts)) * 100.0, 2) if total_attempts else 0.0
    avg_duration_ms = round(sum(durations) / len(durations), 2) if durations else 0.0

    # Available filter options (all non-deleted cases for this user)
    all_services = sorted(
        {s for (s,) in db.execute(select(Case.service).where(Case.owner_id == user.id, Case.deleted_at.is_(None))).all()}
    )

    heatmap_matrix = [
        {"service": svc, "counts": {cls: int(heatmap[svc].get(cls, 0)) for cls in sorted(classes_seen)}}
        for svc in sorted(services_seen)
    ]

    return {
        "total_investigations": total_investigations,
        "completed_investigations": completed_count,
        "total_anomalies_detected": total_anomalies,
        "cases_with_anomalies": cases_with_anomalies,
        "total_attempts": total_attempts,
        "total_failures": total_failures,
        "success_rate_pct": success_rate_pct,
        "failure_rate_pct": failure_rate_pct,
        "avg_investigation_duration_ms": avg_duration_ms,
        "severity_distribution": [
            {"severity": k, "count": v} for k, v in severity_counts.items()
        ],
        "root_cause_distribution": [
            {"classification": k, "count": v}
            for k, v in sorted(root_cause_counts.items(), key=lambda x: -x[1])
        ],
        "heatmap": {
            "services": sorted(services_seen),
            "classifications": sorted(classes_seen),
            "rows": heatmap_matrix,
        },
        "filters_available": {
            "services": all_services,
            "classifications": sorted(classes_seen),
            "severities": ["Critical", "High", "Medium", "Low", "Normal"],
        },
    }


@router.get("/trends")
def analytics_trends(
    date_from: Optional[str] = Query(default=None, alias="from"),
    date_to: Optional[str] = Query(default=None, alias="to"),
    service: Optional[str] = Query(default=None),
    severity: Optional[str] = Query(default=None),
    classification: Optional[str] = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Per-case time-series trends: request volume, response latency, error rate, anomaly count."""
    rows = _owner_cases_bundle(db, user.id, date_from, date_to, service, severity, classification)
    # Reverse to chronological order for trend charts
    rows_chrono = list(reversed(rows))
    case_ids = [c.id for c, _, _, _ in rows_chrono]

    # Bulk-load incident summary feature rows (avoids N+1!)
    feat_map: dict[str, dict[str, Any]] = {}
    if case_ids:
        feat_rows = db.scalars(
            select(AnomalyFeature).where(
                AnomalyFeature.case_id.in_(case_ids),
                AnomalyFeature.is_incident_summary.is_(True),
            )
        ).all()
        for f in feat_rows:
            feat_map[f.case_id] = f.features_json or {}

    points = []
    for c, j, r, a in rows_chrono:
        body = r.body_json if (r and isinstance(r.body_json, dict)) else {}
        feats = feat_map.get(c.id, {})
        avg_lat = feats.get("avg_latency_ms")
        p95_lat = feats.get("p95_latency_ms")
        if avg_lat is None and isinstance(body.get("timeline"), list):
            meds = [b.get("median_latency_ms") for b in body["timeline"] if isinstance(b, dict) and b.get("median_latency_ms") is not None]
            if meds:
                avg_lat = round(sum(float(m) for m in meds) / len(meds), 2)
                p95_lat = round(max(float(m) for m in meds), 2)

        points.append(
            {
                "case_id": c.id,
                "service": c.service,
                "created_at": _utc_cmp(c.created_at).strftime("%Y-%m-%dT%H:%M:%SZ") if c.created_at else "",
                "label": f"{c.id[-6:]}",
                "classification": r.classification if r else "pending",
                "attempts": int(body.get("attempts") or 0),
                "failures": int(body.get("failures") or 0),
                "error_rate_pct": round(float(body.get("failure_rate_pct") or 0.0), 2),
                "avg_latency_ms": float(avg_lat) if avg_lat is not None else 0.0,
                "p95_latency_ms": float(p95_lat) if p95_lat is not None else 0.0,
                "duration_ms": _job_duration_ms(j) or 0.0,
                "anomaly_count": int(a.anomaly_count) if (a and a.available) else 0,
                "severity": a.severity if (a and a.available and a.severity) else "Normal",
            }
        )
    return {"points": points, "total": len(points)}


@router.get("/anomalies")
def analytics_anomalies(
    severity: Optional[str] = Query(default=None),
    service: Optional[str] = Query(default=None),
    date_from: Optional[str] = Query(default=None, alias="from"),
    date_to: Optional[str] = Query(default=None, alias="to"),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Paginated owner-isolated anomaly detection results."""
    rows = _owner_cases_bundle(db, user.id, date_from, date_to, service, severity, None)
    items = []
    for c, _j, r, a in rows:
        if a is None:
            continue
        items.append(
            {
                "id": a.id,
                "case_id": c.id,
                "service": c.service,
                "classification": r.classification if r else "pending",
                "model_version": a.model_version,
                "available": a.available,
                "status": a.status,
                "severity": a.severity,
                "anomaly_count": int(a.anomaly_count or 0),
                "max_anomaly_score": a.max_anomaly_score,
                "mean_anomaly_score": a.mean_anomaly_score,
                "patterns": a.detected_patterns_json or [],
                "flagged_minutes": a.flagged_minutes_json or [],
                "explanation": a.explanation,
                "recommendations": a.recommendations_json or [],
                "created_at": _utc_cmp(a.created_at).strftime("%Y-%m-%dT%H:%M:%SZ") if a.created_at else None,
            }
        )
    page = items[offset : offset + limit]
    return {"items": page, "total": len(items), "limit": limit, "offset": offset}


@router.get("/evaluation")
def analytics_evaluation(db: Session = Depends(get_db)):
    """Return latest real classification and independent anomaly evaluation metrics (no fabricated numbers)."""
    cls_run = db.scalar(
        select(EvaluationRun)
        .where(EvaluationRun.run_type == "classification")
        .order_by(EvaluationRun.created_at.desc())
        .limit(1)
    )
    anom_run = db.scalar(
        select(EvaluationRun)
        .where(EvaluationRun.run_type == "anomaly")
        .order_by(EvaluationRun.created_at.desc())
        .limit(1)
    )

    classification_data: Optional[dict[str, Any]] = cls_run.metrics_json if cls_run else None
    anomaly_data: Optional[dict[str, Any]] = anom_run.metrics_json if anom_run else None

    if classification_data is None and EVAL_RESULTS_FILE.exists():
        try:
            classification_data = json.loads(EVAL_RESULTS_FILE.read_text(encoding="utf-8"))
        except Exception:
            classification_data = None

    if anomaly_data is None and ANOMALY_EVAL_FILE.exists():
        try:
            anomaly_data = json.loads(ANOMALY_EVAL_FILE.read_text(encoding="utf-8"))
        except Exception:
            anomaly_data = None

    return {
        "classification": classification_data,
        "anomaly": anomaly_data,
        "source": "database" if (cls_run or anom_run) else "evaluation_files",
    }


@router.get("/provider-performance")
def analytics_provider_performance(
    scope: str = Query(default="all", pattern="^(all|mine)$"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Aggregate real AI provider latency, tokens, verification, and fallback telemetry (zero secrets)."""
    stmt = select(ProviderMetric).order_by(ProviderMetric.created_at.desc())
    if scope == "mine":
        user_case_ids = db.scalars(
            select(Case.id).where(Case.owner_id == user.id, Case.deleted_at.is_(None))
        ).all()
        if not user_case_ids:
            return {"providers": [], "total_calls": 0}
        stmt = stmt.where(ProviderMetric.case_id.in_(user_case_ids))

    rows = db.scalars(stmt.limit(500)).all()
    buckets: dict[tuple[str, str], dict[str, Any]] = defaultdict(
        lambda: {
            "calls": 0,
            "verified": 0,
            "fallbacks": 0,
            "latencies": [],
            "total_tokens": 0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
        }
    )
    for m in rows:
        key = (m.provider, m.model or "n/a")
        b = buckets[key]
        b["calls"] += 1
        if m.verified:
            b["verified"] += 1
        if m.fallback_reason:
            b["fallbacks"] += 1
        if m.latency_ms is not None:
            b["latencies"].append(float(m.latency_ms))
        b["total_tokens"] += int(m.total_tokens or 0)
        b["prompt_tokens"] += int(m.prompt_tokens or 0)
        b["completion_tokens"] += int(m.completion_tokens or 0)

    providers = []
    for (prov, model), b in sorted(buckets.items()):
        lats = sorted(b["latencies"])
        avg_lat = round(sum(lats) / len(lats), 1) if lats else None
        p95_lat = round(lats[min(len(lats) - 1, int(len(lats) * 0.95))], 1) if lats else None
        providers.append(
            {
                "provider": prov,
                "model": model,
                "calls": b["calls"],
                "verified_calls": b["verified"],
                "fallback_calls": b["fallbacks"],
                "fallback_rate_pct": round((b["fallbacks"] / max(1, b["calls"])) * 100.0, 1),
                "avg_latency_ms": avg_lat,
                "p95_latency_ms": p95_lat,
                "total_tokens": b["total_tokens"],
                "prompt_tokens": b["prompt_tokens"],
                "completion_tokens": b["completion_tokens"],
            }
        )
    return {"providers": providers, "total_calls": len(rows)}


@router.get("/historical-comparison/{case_id}")
def analytics_historical_comparison(
    case_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Compare one owner-isolated case against prior incidents for the same service or failure class."""
    target_case = db.get(Case, case_id)
    if target_case is None or target_case.deleted_at is not None or target_case.owner_id != user.id:
        raise HTTPException(
            status_code=404,
            detail={"error_code": "CASE_NOT_FOUND", "message": f"Case {case_id} not found."},
        )
    target_report = db.get(Report, case_id)
    if target_report is None:
        return {"available": False, "case_id": case_id, "summary": "Report not completed yet.", "similar_cases": []}

    target_body = target_report.body_json if isinstance(target_report.body_json, dict) else {}
    target_rate = float(target_body.get("failure_rate_pct") or 0.0)

    prior_rows = db.execute(
        select(Case, Job, Report, AnomalyResult)
        .join(Report, Report.case_id == Case.id)
        .outerjoin(Job, Job.case_id == Case.id)
        .outerjoin(AnomalyResult, AnomalyResult.case_id == Case.id)
        .where(
            Case.owner_id == user.id,
            Case.deleted_at.is_(None),
            Case.id != case_id,
            (Case.service == target_case.service) | (Report.classification == target_report.classification),
        )
        .order_by(Case.created_at.desc())
        .limit(10)
    ).all()

    if not prior_rows:
        return {
            "available": False,
            "case_id": case_id,
            "sample_size": 0,
            "service": target_case.service,
            "classification": target_report.classification,
            "avg_prior_failure_rate_pct": None,
            "avg_prior_attempts": None,
            "avg_prior_duration_ms": None,
            "failure_rate_delta_pct": None,
            "summary": "No prior comparable incidents recorded yet for this service or failure class.",
            "similar_cases": [],
        }

    rates, attempts_list, durs = [], [], []
    similar = []
    for c, j, r, a in prior_rows:
        b = r.body_json if isinstance(r.body_json, dict) else {}
        fr = float(b.get("failure_rate_pct") or 0.0)
        att = int(b.get("attempts") or 0)
        dur = _job_duration_ms(j)
        rates.append(fr)
        attempts_list.append(att)
        if dur is not None:
            durs.append(dur)
        similar.append(
            {
                "case_id": c.id,
                "service": c.service,
                "classification": r.classification,
                "failure_rate_pct": round(fr, 2),
                "attempts": att,
                "duration_ms": dur,
                "severity": a.severity if a else None,
                "created_at": _utc_cmp(c.created_at).strftime("%Y-%m-%dT%H:%M:%SZ") if c.created_at else None,
            }
        )

    avg_rate = round(sum(rates) / len(rates), 2)
    avg_att = round(sum(attempts_list) / len(attempts_list), 1)
    avg_dur = round(sum(durs) / len(durs), 2) if durs else None
    delta = round(target_rate - avg_rate, 2)
    direction = "higher" if delta > 0 else ("lower" if delta < 0 else "equal to")
    return {
        "available": True,
        "case_id": case_id,
        "sample_size": len(prior_rows),
        "service": target_case.service,
        "classification": target_report.classification,
        "avg_prior_failure_rate_pct": avg_rate,
        "avg_prior_attempts": avg_att,
        "avg_prior_duration_ms": avg_dur,
        "failure_rate_delta_pct": delta,
        "summary": (
            f"Current failure rate ({target_rate:.1f}%) is {abs(delta):.1f} pts {direction} "
            f"the mean of {len(prior_rows)} prior comparable incident(s) ({avg_rate:.1f}%)."
        ),
        "similar_cases": similar,
    }


@router.get("/models")
def analytics_models(db: Session = Depends(get_db)):
    """List registered ML anomaly model versions with thresholds and calibration metadata."""
    rows = db.scalars(
        select(MLModelVersion).order_by(MLModelVersion.trained_at.desc())
    ).all()
    return {
        "models": [
            {
                "version": m.version,
                "algorithm": m.algorithm,
                "status": m.status,
                "training_rows": m.training_rows,
                "feature_count": len(m.feature_names_json or []),
                "feature_names": m.feature_names_json or [],
                "thresholds": m.thresholds_json or {},
                "metrics": m.metrics_json or {},
                "train_sha256": m.train_sha256,
                "trained_at": _utc_cmp(m.trained_at).strftime("%Y-%m-%dT%H:%M:%SZ") if m.trained_at else None,
                "is_active": m.is_active,
            }
            for m in rows
        ]
    }

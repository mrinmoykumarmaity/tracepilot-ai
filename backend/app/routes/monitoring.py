"""Phase 5 System Health & Operational Monitoring REST API (real metrics only, zero secrets)."""

from __future__ import annotations

import shutil
import time
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import check_db_ready, get_db
from app.models import Case, Job, ProviderMetric, User
from app.security import get_current_user

router = APIRouter(prefix="/monitoring", tags=["monitoring"])

_STARTED_AT = time.monotonic()


def _disk_status() -> dict:
    try:
        usage = shutil.disk_usage(Path.cwd())
        total_gb = round(usage.total / (1024 ** 3), 2)
        used_gb = round(usage.used / (1024 ** 3), 2)
        free_gb = round(usage.free / (1024 ** 3), 2)
        used_pct = round((usage.used / max(1, usage.total)) * 100.0, 1)
        return {
            "total_gb": total_gb,
            "used_gb": used_gb,
            "free_gb": free_gb,
            "used_pct": used_pct,
            "healthy": free_gb >= 2.0,
            "scope": "container_vm_filesystem",
            "note": "Reflects the Docker VM or local filesystem where the API process runs; monitor host disk separately.",
        }
    except Exception:
        return {"total_gb": None, "used_gb": None, "free_gb": None, "used_pct": None, "healthy": False, "scope": "unavailable"}


def _worker_status(db: Session) -> dict:
    """Determine worker health via shared cross-container heartbeat file, local heartbeat, or queue state."""
    settings = get_settings()
    candidates = [
        ("shared_heartbeat", Path(settings.private_storage_dir) / ".worker_heartbeat"),
        ("local_heartbeat", Path("/tmp/worker_heartbeat")),
    ]
    for source, hb_path in candidates:
        if hb_path.exists():
            try:
                age_s = round(max(0.0, time.time() - float(hb_path.read_text(encoding="utf-8").strip())), 1)
                return {"source": source, "healthy": age_s < 30.0, "heartbeat_age_s": age_s}
            except Exception:
                continue
    running = db.scalar(select(func.count(Job.case_id)).where(Job.state == "running")) or 0
    return {"source": "queue_state", "healthy": True, "heartbeat_age_s": None, "running_jobs": int(running)}


@router.get("/health")
def system_health(
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Authenticated System Health dashboard payload backed strictly by live metrics (zero secrets).

    Guest/demo sessions are blocked from accessing operational/administrative metrics.
    """
    if user.role == "guest" or get_settings().upload_mode == "sample_only":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error_code": "DEMO_ADMIN_RESTRICTED",
                "message": "Operational system health metrics are restricted to signed-in private workspace accounts.",
                "request_id": getattr(request.state, "request_id", "unknown"),
            },
        )
    from app_worker.ai_workflow import check_providers_status
    from app_worker.rag import get_chroma_status
    from tracepilot_shared.ml.detector import get_default_detector

    settings = get_settings()

    # Database latency probe
    t_db = time.perf_counter()
    db_ok = check_db_ready()
    db_latency_ms = round((time.perf_counter() - t_db) * 1000.0, 2)

    # Queue depth & failed job stats (global counts safe; error codes only, no private payloads)
    state_rows = db.execute(select(Job.state, func.count(Job.case_id)).group_by(Job.state)).all()
    queue_counts = {"queued": 0, "running": 0, "completed": 0, "failed": 0}
    for st, cnt in state_rows:
        if st in queue_counts:
            queue_counts[st] = int(cnt or 0)

    # Investigation duration percentiles from completed jobs
    timings_rows = db.scalars(
        select(Job.stage_timings_json)
        .where(Job.state == "completed", Job.stage_timings_json.is_not(None))
        .order_by(Job.completed_at.desc())
        .limit(200)
    ).all()
    durations: list[float] = []
    for tm in timings_rows:
        if not isinstance(tm, dict):
            continue
        # Avoid double-counting nested anomaly_ms inside classification_ms for legacy records
        if "total_ms" in tm and isinstance(tm["total_ms"], (int, float)):
            durations.append(float(tm["total_ms"]))
        else:
            d = sum(float(v) for k, v in tm.items() if k != "anomaly_ms" and isinstance(v, (int, float)))
            if d > 0:
                durations.append(d)
    durations.sort()
    n_d = len(durations)
    latency_stats = {
        "sample_size": n_d,
        "avg_ms": round(sum(durations) / n_d, 1) if n_d else None,
        "p50_ms": round(durations[int(n_d * 0.50)], 1) if n_d else None,
        "p95_ms": round(durations[min(n_d - 1, int(n_d * 0.95))], 1) if n_d else None,
    }

    # AI fallback frequency from provider_metrics
    total_ai_calls = int(db.scalar(select(func.count(ProviderMetric.id))) or 0)
    fallback_ai_calls = int(
        db.scalar(select(func.count(ProviderMetric.id)).where(ProviderMetric.fallback_reason.is_not(None))) or 0
    )
    fallback_rate_pct = round((fallback_ai_calls / max(1, total_ai_calls)) * 100.0, 1) if total_ai_calls else 0.0

    # Recent failed error codes (only for current user's own non-deleted cases — zero cross-tenant leakage!)
    recent_failed = db.execute(
        select(Case.id, Case.service, Job.error_code, Job.completed_at)
        .join(Job, Job.case_id == Case.id)
        .where(Case.owner_id == user.id, Case.deleted_at.is_(None), Job.state == "failed")
        .order_by(Job.completed_at.desc())
        .limit(10)
    ).all()

    # Reuse cached AI status (never exposes secrets)
    ai_st = check_providers_status() if settings.ai_enabled else {
        "ai_enabled": False,
        "ollama": {"reachable": False, "configured_model": settings.ollama_model},
        "groq": {"enabled": False, "reachable": False, "configured_model": settings.groq_model},
    }
    chroma_st = get_chroma_status()
    det = get_default_detector()
    worker_st = _worker_status(db)
    disk_st = _disk_status()

    overall_ok = bool(db_ok and worker_st["healthy"] and disk_st["healthy"])
    return {
        "status": "healthy" if overall_ok else "degraded",
        "uptime_seconds": round(time.monotonic() - _STARTED_AT, 1),
        "app_env": settings.app_env,
        "upload_mode": settings.upload_mode,
        "api": {"healthy": True, "version": "1.0.0"},
        "database": {"healthy": db_ok, "dialect": "mysql" if settings.is_mysql else "sqlite", "latency_ms": db_latency_ms},
        "worker": worker_st,
        "ai_providers": {
            "ai_enabled": bool(settings.ai_enabled),
            "ollama_reachable": bool((ai_st.get("ollama") or {}).get("reachable")),
            "ollama_model": (ai_st.get("ollama") or {}).get("configured_model"),
            "groq_enabled": bool(settings.groq_enabled),
            "groq_reachable": bool((ai_st.get("groq") or {}).get("reachable")),
            "groq_model": (ai_st.get("groq") or {}).get("configured_model"),
            "total_calls": total_ai_calls,
            "fallback_calls": fallback_ai_calls,
            "fallback_rate_pct": fallback_rate_pct,
        },
        "chromadb": chroma_st,
        "ml_model": {
            "available": det.available,
            "version": det.model_version,
            "algorithm": det.algorithm,
            "decision_threshold": round(det.decision_threshold, 6) if det.available else None,
        },
        "queue": queue_counts,
        "latency_ms": latency_stats,
        "disk": disk_st,
        "recent_failures": [
            {
                "case_id": r.id,
                "service": r.service,
                "error_code": r.error_code or "WORKER_ERROR",
                "completed_at": r.completed_at.isoformat() if r.completed_at else None,
            }
            for r in recent_failed
        ],
    }

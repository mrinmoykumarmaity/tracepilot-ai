"""AI provider status, ChromaDB semantic search, reindex, and persisted performance metrics routes (zero secrets)."""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

PROJECT_ROOT = Path(__file__).resolve().parents[3]
for p in (PROJECT_ROOT / "shared", PROJECT_ROOT / "worker"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from app.config import get_settings
from app.demo_quota import get_demo_quota_status
from app.db import get_db
from app.models import ProviderMetric, User
from app.security import get_current_user

router = APIRouter(prefix="/ai", tags=["ai"])

_STATUS_CACHE: dict[str, Any] = {"ts": 0.0, "data": None}
_STATUS_TTL_SECONDS = 10.0


@router.get("/status")
def get_ai_status(refresh: bool = Query(default=False)):
    """Return live connectivity, configured models, latency, and ChromaDB index status (10s TTL cache, no secrets)."""
    now = time.monotonic()
    if not refresh and _STATUS_CACHE["data"] is not None and (now - _STATUS_CACHE["ts"]) < _STATUS_TTL_SECONDS:
        return _STATUS_CACHE["data"]
    from app_worker.ai_workflow import check_providers_status
    data = check_providers_status()
    _STATUS_CACHE["ts"] = now
    _STATUS_CACHE["data"] = data
    return data


@router.get("/rag/search")
def semantic_rag_search(
    q: str = Query(..., min_length=2, max_length=300),
    failure_class: Optional[str] = Query(default=None),
    top_k: int = Query(default=5, ge=1, le=10),
    db: Session = Depends(get_db),
):
    """Run real semantic search over the persistent ChromaDB runbook index (runbooks only)."""
    from app_worker.rag import retrieve_runbook_sections

    target_class = failure_class.strip() if failure_class and failure_class.strip() else "all"
    allow_all = target_class == "all"
    sections, src = retrieve_runbook_sections(
        db=db,
        failure_class="rate_limit" if allow_all else target_class,
        query_text=q,
        top_k=top_k,
        min_similarity=0.0,
        allow_unfiltered_for_qa=allow_all,
    )
    return {
        "query": q,
        "failure_class": target_class,
        "source": src,
        "count": len(sections),
        "results": sections,
    }


@router.get("/metrics")
def get_provider_metrics(db: Session = Depends(get_db)):
    """Return aggregated real provider performance telemetry stored in SQL."""
    rows = db.execute(
        select(
            ProviderMetric.provider,
            ProviderMetric.model,
            func.count(ProviderMetric.id).label("calls"),
            func.avg(ProviderMetric.latency_ms).label("avg_latency_ms"),
            func.sum(ProviderMetric.total_tokens).label("sum_tokens"),
        )
        .group_by(ProviderMetric.provider, ProviderMetric.model)
    ).all()

    recent = db.scalars(
        select(ProviderMetric).order_by(ProviderMetric.created_at.desc()).limit(15)
    ).all()

    return {
        "summary": [
            {
                "provider": r.provider,
                "model": r.model or "n/a",
                "calls": int(r.calls or 0),
                "avg_latency_ms": round(float(r.avg_latency_ms), 1) if r.avg_latency_ms is not None else None,
                "total_tokens": int(r.sum_tokens) if r.sum_tokens is not None else 0,
            }
            for r in rows
        ],
        "recent": [
            {
                "id": m.id,
                "case_id": m.case_id,
                "operation": m.operation,
                "provider": m.provider,
                "model": m.model,
                "mode": m.mode,
                "verified": m.verified,
                "is_sample": m.is_sample,
                "latency_ms": m.latency_ms,
                "prompt_tokens": m.prompt_tokens,
                "completion_tokens": m.completion_tokens,
                "total_tokens": m.total_tokens,
                "fallback_reason": m.fallback_reason,
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in recent
        ],
    }


@router.get("/demo-quota")
def get_my_demo_quota(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Return remaining public-demo AI call quota for the current session and global UTC day."""
    return get_demo_quota_status(db, user.id)


@router.post("/rag/reindex")
def reindex_rag(request: Request, db: Session = Depends(get_db)):
    """Rebuild the persistent ChromaDB runbook collection (runbooks only; zero incident data)."""
    if get_settings().upload_mode == "sample_only":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error_code": "DEMO_ADMIN_RESTRICTED",
                "message": "Runbook reindexing is disabled in public demo mode.",
                "request_id": getattr(request.state, "request_id", "unknown"),
            },
        )
    from app_worker.rag import index_runbooks_to_chroma
    return index_runbooks_to_chroma(db, force_reindex=True)

"""Health and readiness endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Response, status

from app.config import get_settings
from app.db import check_db_ready

router = APIRouter(tags=["health"])


@router.get("/health")
def health():
    settings = get_settings()
    return {
        "status": "ok",
        "service": "tracepilot-api",
        "upload_mode": settings.upload_mode,
        "ai_provider": settings.ai_provider if settings.ai_enabled else "disabled",
    }


@router.get("/ready")
def ready(response: Response):
    db_ok = check_db_ready()
    if not db_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "not_ready", "database": "unavailable"}
    return {"status": "ready", "database": "ok"}

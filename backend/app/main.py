"""FastAPI application entrypoint with request ID middleware, CORS, and structured error handling."""

from __future__ import annotations

import logging
import sys
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

# Ensure shared package is importable
PROJECT_ROOT = Path(__file__).resolve().parents[2]
SHARED_DIR = str(PROJECT_ROOT / "shared")
if SHARED_DIR not in sys.path:
    sys.path.insert(0, SHARED_DIR)

from app.config import get_settings
from app.routes import ai, analytics, auth, cases, health, samples
from app.seed import seed_all

logging.basicConfig(
    level=get_settings().log_level,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("tracepilot.api")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        seed_all()
        logger.info("TracePilot startup seed complete.")
    except Exception as exc:
        logger.warning("Startup seed skipped or failed: %s", type(exc).__name__)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="TracePilot API",
        version="1.0.0",
        description="AI-assisted incident investigation platform API (rules-first, evidence-backed).",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "Accept"],
        expose_headers=["X-Request-ID", "Content-Disposition"],
    )

    @app.middleware("http")
    async def request_context_middleware(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        request.state.request_id = request_id
        started = time.perf_counter()
        response = await call_next(request)
        duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        # Operational log: never log raw inputs, prompts, tokens, or response bodies
        logger.info(
            "req_id=%s method=%s path=%s status=%s duration_ms=%s",
            request_id,
            request.method,
            request.url.path,
            response.status_code,
            duration_ms,
        )
        return response

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException):
        req_id = getattr(request.state, "request_id", "unknown")
        if isinstance(exc.detail, dict) and "error_code" in exc.detail:
            body = exc.detail
            body.setdefault("request_id", req_id)
        else:
            body = {
                "error_code": f"HTTP_{exc.status_code}",
                "message": str(exc.detail),
                "request_id": req_id,
            }
        return JSONResponse(status_code=exc.status_code, content=body, headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, _exc: RequestValidationError):
        req_id = getattr(request.state, "request_id", "unknown")
        return JSONResponse(
            status_code=422,
            content={
                "error_code": "VALIDATION_ERROR",
                "message": "One or more request fields are invalid.",
                "request_id": req_id,
            },
        )

    app.include_router(health.router)
    app.include_router(ai.router, prefix="/api/v1")
    app.include_router(analytics.router, prefix="/api/v1")
    app.include_router(auth.router, prefix="/api/v1")
    app.include_router(samples.router, prefix="/api/v1")
    app.include_router(cases.router, prefix="/api/v1")

    return app


app = create_app()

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
from app.logging_utils import configure_json_logging
from app.rate_limit import api_limiter, enforce_rate_limit
from app.routes import ai, analytics, auth, cases, health, monitoring, samples
from app.seed import seed_all

configure_json_logging(service_name="tracepilot-api", level=get_settings().log_level)
logger = logging.getLogger("tracepilot.api")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    config_warnings = settings.validate_production_config()
    for w in config_warnings:
        logger.warning("config_warning: %s", w)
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

        rl_headers: dict[str, str] = {}
        if request.method != "OPTIONS" and request.url.path.startswith("/api/"):
            try:
                lim, rem = enforce_rate_limit(request, api_limiter)
                rl_headers = {"X-RateLimit-Limit": str(lim), "X-RateLimit-Remaining": str(rem)}
            except HTTPException as exc:
                body = dict(exc.detail) if isinstance(exc.detail, dict) else {"error_code": "RATE_LIMITED", "message": str(exc.detail), "request_id": request_id}
                resp = JSONResponse(status_code=exc.status_code, content=body, headers=exc.headers)
                resp.headers["X-Request-ID"] = request_id
                resp.headers["X-Content-Type-Options"] = "nosniff"
                return resp

        try:
            response = await call_next(request)
        except Exception as exc:
            duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
            logger.error(
                "Unhandled request error",
                extra={"request_id": request_id, "duration_ms": duration_ms, "error_category": type(exc).__name__},
            )
            response = JSONResponse(
                status_code=500,
                content={
                    "error_code": "INTERNAL_ERROR",
                    "message": "An unexpected server error occurred.",
                    "request_id": request_id,
                },
            )

        duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
        for k, v in rl_headers.items():
            response.headers[k] = v

        # Operational structured JSON log: never log raw inputs, prompts, tokens, or response bodies
        logger.info(
            "method=%s path=%s status=%s",
            request.method,
            request.url.path,
            response.status_code,
            extra={"request_id": request_id, "duration_ms": duration_ms},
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
    app.include_router(monitoring.router, prefix="/api/v1")
    app.include_router(auth.router, prefix="/api/v1")
    app.include_router(samples.router, prefix="/api/v1")
    app.include_router(cases.router, prefix="/api/v1")

    return app


app = create_app()

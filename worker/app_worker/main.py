"""Separate TracePilot Python worker daemon: claims jobs, renews 15s leases every 5s, runs retention sweeps."""

from __future__ import annotations

import logging
import signal
import sys
import threading
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
for p in (PROJECT_ROOT / "shared", PROJECT_ROOT / "backend", PROJECT_ROOT / "worker"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from app.config import get_settings
from app.db import SessionLocal, engine, init_db_tables
from app.logging_utils import configure_json_logging
from app.queue import claim_next_job, renew_lease
from app.seed import seed_all
from app.storage import run_retention_sweep
from app_worker.pipeline import process_claimed_job
from app_worker.rag import index_runbooks_to_chroma
from tracepilot_shared.ml.detector import get_default_detector

HEARTBEAT_FILE = Path("/tmp/worker_heartbeat") if Path("/tmp").exists() else PROJECT_ROOT / "data" / "worker_heartbeat"


def _warmup_ollama_async(base_url: str, model: str) -> None:
    """Best-effort background warm-up so the first investigation avoids Ollama cold-start timeouts."""
    def _ping():
        try:
            import httpx
            httpx.post(
                f"{base_url.rstrip('/')}/api/generate",
                json={"model": model, "prompt": "OK", "stream": False, "keep_alive": "10m", "options": {"num_predict": 2}},
                timeout=60.0,
            )
            logger.info("Ollama warm-up complete for model=%s", model)
        except Exception as exc:
            logger.debug("Ollama warm-up skipped (%s).", type(exc).__name__)
    threading.Thread(target=_ping, daemon=True).start()


def _touch_heartbeat() -> None:
    now_txt = str(time.time())
    targets = [HEARTBEAT_FILE]
    try:
        shared_hb = Path(get_settings().private_storage_dir) / ".worker_heartbeat"
        targets.append(shared_hb)
    except Exception:
        pass
    for path in targets:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(now_txt, encoding="utf-8")
        except Exception:
            pass

configure_json_logging(service_name="tracepilot-worker", level=get_settings().log_level)
logger = logging.getLogger("tracepilot.worker")

_stop_event = threading.Event()


def _heartbeat_loop(case_id: str, lease_token: str, interval_s: float, done_event: threading.Event) -> None:
    while not done_event.wait(timeout=interval_s):
        _touch_heartbeat()
        db = SessionLocal()
        try:
            ok = renew_lease(db, case_id, lease_token)
            if not ok:
                logger.info("Heartbeat stopped for case_id=%s (lease lost or case deleted).", case_id)
                break
        except Exception as exc:
            logger.warning("Heartbeat error for case_id=%s: %s", case_id, type(exc).__name__)
        finally:
            db.close()


def run_worker_forever(poll_interval_s: float = 0.5) -> None:
    settings = get_settings()
    init_db_tables()
    try:
        seed_all()
        db_init = SessionLocal()
        try:
            idx_res = index_runbooks_to_chroma(db_init)
            logger.info("Runbook Chroma index status: %s", idx_res)
        finally:
            db_init.close()
        det = get_default_detector()
        logger.info("ML Anomaly model status: available=%s version=%s", det.available, det.model_version)
        if settings.ai_enabled and settings.ollama_base_url:
            _warmup_ollama_async(settings.ollama_base_url, settings.ollama_model)
    except Exception as exc:
        logger.warning("Worker startup initialization warning: %s", type(exc).__name__)

    logger.info(
        "TracePilot worker started (lease=%ss heartbeat=%ss ai_enabled=%s provider=%s)",
        settings.job_lease_seconds,
        settings.job_heartbeat_seconds,
        settings.ai_enabled,
        settings.ai_provider,
    )

    last_sweep = time.monotonic()

    while not _stop_event.is_set():
        _touch_heartbeat()
        db = SessionLocal()
        try:
            # Run retention / deletion purge sweep every 60 seconds
            if time.monotonic() - last_sweep >= 60.0:
                stats = run_retention_sweep(db)
                if any(v > 0 for v in stats.values()):
                    logger.info("Retention sweep: %s", stats)
                last_sweep = time.monotonic()

            job = claim_next_job(db)
            if job is None:
                db.close()
                _stop_event.wait(timeout=poll_interval_s)
                continue

            case_id = job.case_id
            lease_token = job.lease_token or ""
            done_event = threading.Event()
            hb = threading.Thread(
                target=_heartbeat_loop,
                args=(case_id, lease_token, float(settings.job_heartbeat_seconds), done_event),
                daemon=True,
            )
            hb.start()
            try:
                process_claimed_job(db, case_id, lease_token)
            finally:
                done_event.set()
                hb.join(timeout=2.0)
        except Exception as exc:
            err_name = type(exc).__name__
            logger.exception("Worker loop error: %s", err_name, extra={"error_category": err_name})
            if "OperationalError" in err_name or "InterfaceError" in err_name:
                try:
                    engine.dispose()
                except Exception:
                    pass
            _stop_event.wait(timeout=2.0)
        finally:
            db.close()

    logger.info("TracePilot worker stopped cleanly.")


def _handle_signal(_sig, _frame):
    logger.info("Shutdown signal received; stopping worker after active job...")
    _stop_event.set()


if __name__ == "__main__":
    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)
    run_worker_forever()

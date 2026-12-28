# TracePilot — Observability & Monitoring Guide

## 1. Structured JSON Logging
Both `tracepilot-api` and `tracepilot-worker` use `backend/app/logging_utils.py` (`JSONLogFormatter`) emitting single-line JSON records to stdout:

```json
{
  "timestamp": "2026-12-28T21:58:00.450958Z",
  "level": "INFO",
  "service": "tracepilot-api",
  "logger": "tracepilot.api",
  "request_id": "b8a75131-a5c9-463b-8d98-34aa0e4c47ce",
  "duration_ms": 1.56,
  "message": "method=GET path=/health status=200"
}
```

Automatic regex scrubbing replaces credential-like strings (`gsk_*`, `sk-*`, `Bearer *`, `api_key=...`, `password=...`, `jwt_secret=...`) with `[REDACTED]` before emission.

## 2. Health & Monitoring Endpoints
| Endpoint | Auth | Purpose |
| --- | --- | --- |
| `GET /health` | Public | Lightweight liveness check (service name, upload mode, AI provider mode) |
| `GET /ready` | Public | Readiness probe verifying database connectivity (`SELECT 1`); returns `503` if unavailable |
| `GET /api/v1/monitoring/health` | **Bearer JWT** | Full System Health payload (API uptime, DB dialect & latency, worker heartbeat freshness, queue depth, latency `avg/p50/p95`, AI provider status & fallback rate, ChromaDB status & chunk count, active ML model version & threshold, disk free/used GB, and **owner-isolated** recent failed error codes) |
| `GET /api/v1/ai/status` | Public | Cached (10s TTL) AI provider connectivity & ChromaDB index status (`?refresh=true` bypasses cache; zero secrets) |
| `GET /api/v1/ai/metrics` | Public | Aggregated SQL telemetry from `provider_metrics` (latency, tokens, calls) |

## 3. System Health Dashboard
Navigate to **System Health** (`frontend/src/pages/SystemHealthPage.tsx`) after signing in to inspect live infrastructure cards, Queue Depth (`queued`, `running`, `completed`, `failed`), Latency & AI Provider status, Disk Space capacity bar, and recent failed error codes.

## 4. Worker Healthcheck
In Docker Compose, `tracepilot-worker` touches `/tmp/worker_heartbeat` on each poll loop and is checked every `15s` (`healthy` when heartbeat age `< 30s`).

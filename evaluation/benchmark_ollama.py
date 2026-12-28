"""Repeatable local Ollama latency benchmark (cold vs warm separated; ZERO paid Groq calls).

Uses compact Phase 5.1 prompt & num_predict=260 / num_ctx=1536 and validates structured JSON output.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import httpx
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "shared", ROOT / "backend", ROOT / "worker"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from app_worker.ai_workflow import _build_prompt, _call_ollama, _extract_json_object
from tracepilot_shared.schemas import EvidenceItem, RecommendedAction

OLLAMA_URL = "http://localhost:11434"
MODEL = "llama3.2"
OUT_FILE = ROOT / "evaluation" / "ollama_benchmark.json"


def _make_prompt(case_idx: int) -> str:
    state = {
        "classification": "rate_limit",
        "permitted_facts": {
            "case_id": f"INC-BENCH-{case_idx:02d}",
            "service": "support-bot",
            "attempts": 200,
            "failures": 150,
            "successes": 50,
            "failure_rate_pct": 75.0,
            "classification": "rate_limit",
            "first_affected_minute": "10:01",
        },
        "evidence_items": [
            EvidenceItem(ref="E01", kind="aggregate", title="Aggregate", summary="150 of 200 unique attempts failed (75.0%) with HTTP 429 rate_limit."),
            EvidenceItem(ref="E02", kind="log_line", title="Sample line", summary="Line 58 attempt a-058 returned HTTP 429 with retry_after_s=30."),
            EvidenceItem(ref="E03", kind="pcap_context", title="PCAP", summary="TCP handshake observed within 2s; encrypted status not inferred."),
        ],
        "retrieved_guides": [
            {"guide_ref": "R01:v1:s2", "heading": "Immediate Checks", "text": "Honor Retry-After headers, reduce client concurrency, and inspect API quota usage."},
        ],
    }
    return _build_prompt(state)  # type: ignore[arg-type]


def main(warm_runs: int = 4) -> None:
    # Unload model first so cold-start measurement is honest (best-effort)
    try:
        httpx.post(f"{OLLAMA_URL}/api/generate", json={"model": MODEL, "prompt": "", "keep_alive": 0}, timeout=15.0)
        time.sleep(1.5)
    except Exception:
        pass

    # 1. Cold-start measurement (n=1)
    cold_ok = False
    cold_ms = None
    cold_tok = None
    cold_err = None
    try:
        raw, usage, lat = _call_ollama(_make_prompt(0), OLLAMA_URL, MODEL, timeout_s=60.0)
        _ = json.loads(_extract_json_object(raw))
        cold_ok = True
        cold_ms = lat
        cold_tok = usage.model_dump()
    except Exception as exc:
        cold_err = f"{type(exc).__name__}: {exc}"

    # 2. Warm steady-state measurements (n=warm_runs)
    warm_lats: list[float] = []
    warm_tokens: list[int] = []
    warm_errors = 0
    for i in range(1, warm_runs + 1):
        try:
            raw, usage, lat = _call_ollama(_make_prompt(i), OLLAMA_URL, MODEL, timeout_s=60.0)
            _ = json.loads(_extract_json_object(raw))
            warm_lats.append(lat)
            if usage.total_tokens is not None:
                warm_tokens.append(usage.total_tokens)
        except Exception:
            warm_errors += 1

    arr = np.array(sorted(warm_lats), dtype=float) if warm_lats else np.array([])
    report = {
        "model": MODEL,
        "options": {"temperature": 0.1, "num_predict": 260, "num_ctx": 1536},
        "cold_start": {
            "n": 1,
            "ok": cold_ok,
            "latency_ms": cold_ms,
            "tokens": cold_tok,
            "error": cold_err,
        },
        "warm_runs": {
            "n": warm_runs,
            "succeeded": len(warm_lats),
            "errors": warm_errors,
            "error_rate_pct": round((warm_errors / max(1, warm_runs)) * 100.0, 1),
            "avg_ms": round(float(np.mean(arr)), 1) if len(arr) else None,
            "p50_ms": round(float(np.percentile(arr, 50)), 1) if len(arr) else None,
            "p95_ms": round(float(np.percentile(arr, 95)), 1) if len(arr) else None,
            "p99_ms": round(float(np.percentile(arr, 99)), 1) if len(arr) else None,
            "avg_total_tokens": round(float(np.mean(warm_tokens)), 1) if warm_tokens else None,
            "raw_latencies_ms": warm_lats,
        },
    }
    OUT_FILE.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

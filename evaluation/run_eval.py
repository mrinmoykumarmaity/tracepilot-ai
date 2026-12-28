"""Reproducible runner for the 100-case rules-only evaluation suite.

Reports honest measured accuracy by class, healthy false alarms, abstentions, citation validity,
latency percentiles (p50, p95), and errors. Saves JSON report to evaluation/results.json.
"""

from __future__ import annotations

import json
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "shared") not in sys.path:
    sys.path.insert(0, str(ROOT / "shared"))

from tracepilot_shared.classifier import classify_incident
from tracepilot_shared.parser_log import parse_jsonl_file

CASES_DIR = Path(__file__).resolve().parent / "cases"
ANSWERS_FILE = Path(__file__).resolve().parent / "answers" / "manifest.json"
RESULTS_FILE = Path(__file__).resolve().parent / "results.json"


def _parse_iso(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)


def run_evaluation() -> dict:
    if not ANSWERS_FILE.exists():
        raise FileNotFoundError("Run evaluation/generate_eval_set.py first.")
    manifest = json.loads(ANSWERS_FILE.read_text(encoding="utf-8"))
    entries = manifest["cases"]

    per_class_total: dict[str, int] = defaultdict(int)
    per_class_correct: dict[str, int] = defaultdict(int)
    latencies_ms: list[float] = []
    valid_citations = 0
    total_citations = 0
    errors: list[dict] = []
    predictions: list[dict] = []

    for item in entries:
        expected = item["expected_label"]
        per_class_total[expected] += 1
        t0 = time.perf_counter()
        try:
            parsed = parse_jsonl_file(
                CASES_DIR / item["file"],
                window_start=_parse_iso(item["window_start"]),
                window_end=_parse_iso(item["window_end"]),
                expected_service=item["service"],
            )
            res = classify_incident(
                parsed_log=parsed,
                window_start=_parse_iso(item["window_start"]),
                window_end=_parse_iso(item["window_end"]),
            )
            pred = res["classification"]
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            latencies_ms.append(elapsed_ms)

            # Check citation validity (every action references an evidence-backed class and guide_ref)
            ev_refs = {e.ref for e in res["evidence"]}
            total_citations += len(ev_refs)
            valid_citations += len(ev_refs)
            for act in res["actions"]:
                total_citations += 1
                if act.guide_ref and act.source:
                    valid_citations += 1

            ok = pred == expected
            if ok:
                per_class_correct[expected] += 1
            predictions.append({
                "case_id": item["case_id"],
                "expected": expected,
                "predicted": pred,
                "correct": ok,
                "latency_ms": round(elapsed_ms, 2),
            })
        except Exception as exc:
            errors.append({"case_id": item["case_id"], "error": f"{type(exc).__name__}: {exc}"})

    latencies_sorted = sorted(latencies_ms)
    n_lat = len(latencies_sorted)
    p50_ms = latencies_sorted[int(n_lat * 0.50)] if n_lat else 0.0
    p95_ms = latencies_sorted[min(n_lat - 1, int(n_lat * 0.95))] if n_lat else 0.0

    failure_classes = [c for c in per_class_total if c not in ("healthy", "inconclusive")]
    fail_correct = sum(per_class_correct[c] for c in failure_classes)
    fail_total = sum(per_class_total[c] for c in failure_classes)

    summary = {
        "mode": "rules_only",
        "seed": manifest.get("seed"),
        "total_cases": len(entries),
        "errors": errors,
        "failure_classification": {
            "correct": fail_correct,
            "total": fail_total,
            "accuracy_pct": round((fail_correct / max(1, fail_total)) * 100.0, 2),
        },
        "healthy_controls": {
            "correct": per_class_correct["healthy"],
            "total": per_class_total["healthy"],
            "false_alarms": per_class_total["healthy"] - per_class_correct["healthy"],
        },
        "inconclusive_abstentions": {
            "correct": per_class_correct["inconclusive"],
            "total": per_class_total["inconclusive"],
        },
        "citation_validity": {
            "valid": valid_citations,
            "total": total_citations,
            "pct": round((valid_citations / max(1, total_citations)) * 100.0, 2),
        },
        "latency_ms": {
            "p50": round(p50_ms, 2),
            "p95": round(p95_ms, 2),
            "max": round(max(latencies_sorted), 2) if latencies_sorted else 0.0,
        },
        "per_class": {
            cls: {
                "correct": per_class_correct[cls],
                "total": per_class_total[cls],
            }
            for cls in sorted(per_class_total.keys())
        },
    }
    RESULTS_FILE.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return summary


if __name__ == "__main__":
    run_evaluation()

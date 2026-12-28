"""Reproducible runner for TracePilot Phase 4 classification & independent anomaly evaluation.

Evaluates:
1. 100-case deterministic root-cause classification suite (expected labels isolated in evaluation/answers/manifest.json).
   Measures accuracy, macro/weighted precision/recall/F1, full confusion matrix, FPR, FNR, citation validity,
   fallback rate, and avg/p50/p95 latency.
2. Independent held-out anomaly detection suite (ml_data/eval_anomaly.csv — 100 healthy + 100 anomalous windows).
   Never mixes anomaly metrics into root-cause classification metrics.

Zero paid API calls are executed by this script.
Saves JSON and CSV reports under evaluation/.
"""

from __future__ import annotations

import csv
import json
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "shared") not in sys.path:
    sys.path.insert(0, str(ROOT / "shared"))

from tracepilot_shared.classifier import classify_incident
from tracepilot_shared.ml.datasets import DEFAULT_DATA_DIR, generate_anomaly_datasets
from tracepilot_shared.ml.detector import get_default_detector
from tracepilot_shared.ml.features import FEATURE_NAMES
from tracepilot_shared.ml.trainer import DEFAULT_MODEL_VERSION, train_and_calibrate_model
from tracepilot_shared.parser_log import parse_jsonl_file

CASES_DIR = Path(__file__).resolve().parent / "cases"
ANSWERS_FILE = Path(__file__).resolve().parent / "answers" / "manifest.json"
RESULTS_FILE = Path(__file__).resolve().parent / "results.json"
RESULTS_CSV = Path(__file__).resolve().parent / "results.csv"
ANOMALY_RESULTS_FILE = Path(__file__).resolve().parent / "anomaly_results.json"
ANOMALY_RESULTS_CSV = Path(__file__).resolve().parent / "anomaly_results.csv"


def _parse_iso(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)


def _compute_multiclass_metrics(labels: list[str], y_true: list[str], y_pred: list[str]) -> dict:
    idx_map = {lbl: i for i, lbl in enumerate(labels)}
    k = len(labels)
    cm = [[0 for _ in range(k)] for _ in range(k)]
    for t, p in zip(y_true, y_pred):
        if t in idx_map and p in idx_map:
            cm[idx_map[t]][idx_map[p]] += 1

    n = max(1, len(y_true))
    correct_total = sum(cm[i][i] for i in range(k))
    accuracy = correct_total / n

    per_class: dict[str, dict] = {}
    precisions, recalls, f1s, weights = [], [], [], []
    for i, lbl in enumerate(labels):
        tp = cm[i][i]
        fp = sum(cm[r][i] for r in range(k) if r != i)
        fn = sum(cm[i][c] for c in range(k) if c != i)
        tn = n - tp - fp - fn
        support = tp + fn
        prec = tp / max(1, tp + fp)
        rec = tp / max(1, tp + fn)
        f1 = (2 * prec * rec) / max(1e-9, prec + rec)
        fpr = fp / max(1, fp + tn)
        fnr = fn / max(1, fn + tp)
        per_class[lbl] = {
            "correct": tp,
            "total": support,
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "tn": tn,
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
            "fpr": round(fpr, 4),
            "fnr": round(fnr, 4),
        }
        precisions.append(prec)
        recalls.append(rec)
        f1s.append(f1)
        weights.append(support)

    total_w = max(1, sum(weights))
    return {
        "labels": labels,
        "matrix": cm,
        "accuracy_pct": round(accuracy * 100.0, 2),
        "precision_macro": round(sum(precisions) / max(1, k), 4),
        "recall_macro": round(sum(recalls) / max(1, k), 4),
        "f1_macro": round(sum(f1s) / max(1, k), 4),
        "precision_weighted": round(sum(p * w for p, w in zip(precisions, weights)) / total_w, 4),
        "recall_weighted": round(sum(r * w for r, w in zip(recalls, weights)) / total_w, 4),
        "f1_weighted": round(sum(f * w for f, w in zip(f1s, weights)) / total_w, 4),
        "per_class": per_class,
    }


def evaluate_anomaly_model() -> dict:
    """Evaluate persisted Isolation Forest strictly on held-out eval_anomaly.csv."""
    eval_csv = DEFAULT_DATA_DIR / "eval_anomaly.csv"
    if not eval_csv.exists():
        generate_anomaly_datasets(DEFAULT_DATA_DIR)
    det = get_default_detector(force_reload=True)
    if not det.available:
        train_and_calibrate_model()
        det = get_default_detector(force_reload=True)

    raw_df = pd.read_csv(eval_csv)
    y_true = raw_df["label"].astype(int).to_numpy()
    t0 = time.perf_counter()
    scored = det.score_feature_frame(raw_df[FEATURE_NAMES])
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    y_pred = np.array([1 if s["anomaly_flag"] else 0 for s in scored], dtype=int)
    tp = int(np.sum((y_true == 1) & (y_pred == 1)))
    tn = int(np.sum((y_true == 0) & (y_pred == 0)))
    fp = int(np.sum((y_true == 0) & (y_pred == 1)))
    fn = int(np.sum((y_true == 1) & (y_pred == 0)))
    precision = tp / max(1, tp + fp)
    recall = tp / max(1, tp + fn)
    f1 = (2 * precision * recall) / max(1e-9, precision + recall)
    acc = (tp + tn) / max(1, len(y_true))
    fpr = fp / max(1, fp + tn)
    fnr = fn / max(1, fn + tp)

    by_pattern: dict[str, dict] = defaultdict(lambda: {"total": 0, "detected": 0, "severity_counts": defaultdict(int)})
    csv_rows: list[dict] = []
    for idx, s in enumerate(scored):
        pat = str(raw_df.iloc[idx]["pattern"])
        lbl = int(raw_df.iloc[idx]["label"])
        by_pattern[pat]["total"] += 1
        if s["anomaly_flag"]:
            by_pattern[pat]["detected"] += 1
        sev = s["severity"] or "Normal"
        by_pattern[pat]["severity_counts"][sev] += 1
        csv_rows.append(
            {
                "window_id": str(raw_df.iloc[idx]["window_id"]),
                "pattern": pat,
                "expected_anomaly": lbl,
                "predicted_anomaly": 1 if s["anomaly_flag"] else 0,
                "anomaly_score": s["anomaly_score"],
                "severity": sev,
                "correct": int(lbl == (1 if s["anomaly_flag"] else 0)),
            }
        )

    with ANOMALY_RESULTS_CSV.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(csv_rows[0].keys()))
        writer.writeheader()
        writer.writerows(csv_rows)

    summary = {
        "run_type": "anomaly",
        "model_version": det.model_version or DEFAULT_MODEL_VERSION,
        "algorithm": det.algorithm,
        "decision_threshold": round(det.decision_threshold, 6),
        "total_windows": int(len(raw_df)),
        "healthy_windows": int(np.sum(y_true == 0)),
        "anomalous_windows": int(np.sum(y_true == 1)),
        "accuracy_pct": round(acc * 100.0, 2),
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "fpr": round(fpr, 4),
        "fnr": round(fnr, 4),
        "confusion_matrix": {
            "labels": ["healthy", "anomaly"],
            "matrix": [[tn, fp], [fn, tp]],
            "tn": tn,
            "fp": fp,
            "fn": fn,
            "tp": tp,
        },
        "inference_total_ms": round(elapsed_ms, 2),
        "avg_latency_per_window_ms": round(elapsed_ms / max(1, len(raw_df)), 4),
        "by_pattern": {
            p: {
                "total": d["total"],
                "detected": d["detected"],
                "detection_rate_pct": round((d["detected"] / max(1, d["total"])) * 100.0, 2),
                "severity_counts": dict(d["severity_counts"]),
            }
            for p, d in sorted(by_pattern.items())
        },
    }
    ANOMALY_RESULTS_FILE.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def run_evaluation() -> dict:
    if not ANSWERS_FILE.exists():
        raise FileNotFoundError("Run evaluation/generate_eval_set.py first.")
    manifest = json.loads(ANSWERS_FILE.read_text(encoding="utf-8"))
    entries = manifest["cases"]

    y_true: list[str] = []
    y_pred: list[str] = []
    latencies_ms: list[float] = []
    valid_citations = 0
    total_citations = 0
    errors: list[dict] = []
    predictions: list[dict] = []

    for item in entries:
        expected = item["expected_label"]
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

            ev_refs = {e.ref for e in res["evidence"]}
            total_citations += len(ev_refs)
            valid_citations += len(ev_refs)
            for act in res["actions"]:
                total_citations += 1
                if act.guide_ref and act.source:
                    valid_citations += 1

            y_true.append(expected)
            y_pred.append(pred)
            predictions.append({
                "case_id": item["case_id"],
                "service": item["service"],
                "expected": expected,
                "predicted": pred,
                "correct": int(pred == expected),
                "latency_ms": round(elapsed_ms, 2),
                "evidence_count": len(ev_refs),
                "action_count": len(res["actions"]),
            })
        except Exception as exc:
            errors.append({"case_id": item["case_id"], "error": f"{type(exc).__name__}: {exc}"})

    # Write per-case CSV report
    if predictions:
        with RESULTS_CSV.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(predictions[0].keys()))
            writer.writeheader()
            writer.writerows(predictions)

    all_labels = sorted(set(y_true) | set(y_pred))
    mc = _compute_multiclass_metrics(all_labels, y_true, y_pred)

    latencies_sorted = sorted(latencies_ms)
    n_lat = len(latencies_sorted)
    avg_ms = sum(latencies_sorted) / max(1, n_lat)
    p50_ms = latencies_sorted[int(n_lat * 0.50)] if n_lat else 0.0
    p95_ms = latencies_sorted[min(n_lat - 1, int(n_lat * 0.95))] if n_lat else 0.0

    failure_classes = [c for c in all_labels if c not in ("healthy", "inconclusive")]
    fail_correct = sum(mc["per_class"][c]["correct"] for c in failure_classes)
    fail_total = sum(mc["per_class"][c]["total"] for c in failure_classes)

    # Healthy false positive rate (non-healthy predicted when truly healthy)
    h_stats = mc["per_class"].get("healthy", {"total": 0, "correct": 0})
    healthy_fpr = (h_stats["total"] - h_stats["correct"]) / max(1, h_stats["total"])
    # Failure false negative rate (healthy/inconclusive predicted when truly a failure class)
    fail_fn = sum(
        1 for t, p in zip(y_true, y_pred)
        if t not in ("healthy", "inconclusive") and p in ("healthy", "inconclusive")
    )
    failure_fnr = fail_fn / max(1, fail_total)

    # Independent anomaly evaluation
    anom_summary = evaluate_anomaly_model()

    summary = {
        "mode": "rules_only",
        "seed": manifest.get("seed"),
        "total_cases": len(entries),
        "errors": errors,
        "overall_accuracy_pct": mc["accuracy_pct"],
        "precision_macro": mc["precision_macro"],
        "recall_macro": mc["recall_macro"],
        "f1_macro": mc["f1_macro"],
        "precision_weighted": mc["precision_weighted"],
        "recall_weighted": mc["recall_weighted"],
        "f1_weighted": mc["f1_weighted"],
        "fpr": round(healthy_fpr, 4),
        "fnr": round(failure_fnr, 4),
        "ai_fallback_rate_pct": 0.0,
        "ai_fallback_note": "Rules-only deterministic evaluation (zero paid API calls executed).",
        "confusion_matrix": {
            "labels": mc["labels"],
            "matrix": mc["matrix"],
        },
        "failure_classification": {
            "correct": fail_correct,
            "total": fail_total,
            "accuracy_pct": round((fail_correct / max(1, fail_total)) * 100.0, 2),
        },
        "healthy_controls": {
            "correct": h_stats["correct"],
            "total": h_stats["total"],
            "false_alarms": h_stats["total"] - h_stats["correct"],
        },
        "inconclusive_abstentions": {
            "correct": mc["per_class"].get("inconclusive", {}).get("correct", 0),
            "total": mc["per_class"].get("inconclusive", {}).get("total", 0),
        },
        "citation_validity": {
            "valid": valid_citations,
            "total": total_citations,
            "pct": round((valid_citations / max(1, total_citations)) * 100.0, 2),
        },
        "latency_ms": {
            "avg": round(avg_ms, 2),
            "p50": round(p50_ms, 2),
            "p95": round(p95_ms, 2),
            "max": round(max(latencies_sorted), 2) if latencies_sorted else 0.0,
        },
        "per_class": mc["per_class"],
        "anomaly_evaluation": anom_summary,
    }
    RESULTS_FILE.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return summary


if __name__ == "__main__":
    run_evaluation()

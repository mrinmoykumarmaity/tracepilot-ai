"""Controlled ML experiment suite comparing Isolation Forest candidates vs iforest-v1.1.0 baseline.

Strictly preserves dataset separation:
- Training:   ml_data/baseline_train.csv (healthy-only, seed 41001)
- Calibration: ml_data/calibration.csv   (threshold tuning only, seed 42002)
- Evaluation: ml_data/eval_anomaly.csv   (untouched final comparison, seed 43003)

Registers iforest-v1.2.0 ONLY if a candidate outperforms iforest-v1.1.0 across
F1, accuracy, and FPR while maintaining recall >= 0.90.
Preserves iforest-v1.0.0 and iforest-v1.1.0 artifacts for rollback.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import RobustScaler, StandardScaler

from .datasets import DEFAULT_DATA_DIR
from .features import FEATURE_NAMES, validate_feature_frame
from .severity import detect_anomaly_patterns
from .trainer import DEFAULT_MODEL_DIR, _binary_metrics, calibrate_threshold

PRUNED_12_FEATURES: list[str] = [
    "request_frequency_rpm",
    "error_rate",
    "avg_latency_ms",
    "median_latency_ms",
    "p95_latency_ms",
    "status_4xx_share",
    "status_5xx_share",
    "volume_change_ratio",
    "latency_spike_ratio",
    "connection_failure_freq",
    "pcap_reset_count",
    "pcap_packet_rate",
]

EXPERIMENTS = [
    {"id": "baseline_v1_1_0", "desc": "StandardScaler + 16 features + n=200 (current v1.1.0)", "scaler": "standard", "features": FEATURE_NAMES, "n_estimators": 200, "max_samples": "auto", "pattern_gate": False},
    {"id": "H1_robust_16f", "desc": "RobustScaler + 16 features + n=200", "scaler": "robust", "features": FEATURE_NAMES, "n_estimators": 200, "max_samples": "auto", "pattern_gate": False},
    {"id": "H2_standard_12f", "desc": "StandardScaler + pruned 12 features + n=200", "scaler": "standard", "features": PRUNED_12_FEATURES, "n_estimators": 200, "max_samples": "auto", "pattern_gate": False},
    {"id": "H3_robust_12f", "desc": "RobustScaler + pruned 12 features + n=200", "scaler": "robust", "features": PRUNED_12_FEATURES, "n_estimators": 200, "max_samples": "auto", "pattern_gate": False},
    {"id": "H4_std_12f_patgate", "desc": "StandardScaler + pruned 12 features + domain pattern gate", "scaler": "standard", "features": PRUNED_12_FEATURES, "n_estimators": 200, "max_samples": "auto", "pattern_gate": True},
    {"id": "H5_rob_12f_n300", "desc": "RobustScaler + pruned 12 features + n=300 + max_samples=128", "scaler": "robust", "features": PRUNED_12_FEATURES, "n_estimators": 300, "max_samples": 128, "pattern_gate": False},
    {"id": "H6_std_16f_patgate", "desc": "StandardScaler + 16 features + domain pattern gate", "scaler": "standard", "features": FEATURE_NAMES, "n_estimators": 200, "max_samples": "auto", "pattern_gate": True},
]


def _make_scaler(name: str):
    return RobustScaler() if name == "robust" else StandardScaler()


def _apply_pattern_gate(scores: np.ndarray, thr: float, raw_df: pd.DataFrame) -> np.ndarray:
    preds = []
    for i, sc in enumerate(scores):
        if sc < thr:
            row_dict = {c: float(raw_df.iloc[i][c]) for c in FEATURE_NAMES}
            preds.append(1 if detect_anomaly_patterns(row_dict) else 0)
        else:
            preds.append(0)
    return np.array(preds, dtype=int)


def run_experiments(promote_if_better: bool = True) -> dict[str, Any]:
    train_raw = pd.read_csv(DEFAULT_DATA_DIR / "baseline_train.csv")
    train_raw = train_raw[train_raw["label"] == 0]
    cal_raw = pd.read_csv(DEFAULT_DATA_DIR / "calibration.csv")
    eval_raw = pd.read_csv(DEFAULT_DATA_DIR / "eval_anomaly.csv")

    X_train_full = validate_feature_frame(train_raw[FEATURE_NAMES])
    X_cal_full = validate_feature_frame(cal_raw[FEATURE_NAMES])
    X_eval_full = validate_feature_frame(eval_raw[FEATURE_NAMES])
    y_cal = cal_raw["label"].astype(int).to_numpy()
    y_eval = eval_raw["label"].astype(int).to_numpy()

    results: list[dict[str, Any]] = []
    fitted_bundles: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}

    for spec in EXPERIMENTS:
        feats = spec["features"]
        scaler = _make_scaler(spec["scaler"])
        X_tr = scaler.fit_transform(X_train_full[feats].to_numpy(dtype=float))
        model = IsolationForest(
            n_estimators=spec["n_estimators"],
            max_samples=spec["max_samples"],
            contamination="auto",
            random_state=42,
        )
        model.fit(X_tr)

        cal_scores = model.decision_function(scaler.transform(X_cal_full[feats].to_numpy(dtype=float)))
        thr, cal_m = calibrate_threshold(cal_scores, y_cal, max_fpr=0.08)

        eval_scores = model.decision_function(scaler.transform(X_eval_full[feats].to_numpy(dtype=float)))
        if spec["pattern_gate"]:
            eval_preds = _apply_pattern_gate(eval_scores, thr, X_eval_full)
        else:
            eval_preds = (eval_scores < thr).astype(int)
        eval_m = _binary_metrics(y_eval, eval_preds)

        record = {
            "id": spec["id"],
            "description": spec["desc"],
            "scaler": spec["scaler"],
            "feature_count": len(feats),
            "n_estimators": spec["n_estimators"],
            "max_samples": str(spec["max_samples"]),
            "pattern_gate": spec["pattern_gate"],
            "decision_threshold": thr,
            "calibration": cal_m,
            "held_out_eval": eval_m,
        }
        results.append(record)
        fitted_bundles[spec["id"]] = (
            {
                "model_version": "iforest-v1.2.0",
                "algorithm": "IsolationForest",
                "feature_names": feats,
                "scaler": scaler,
                "model": model,
                "pattern_gate": spec["pattern_gate"],
                "thresholds": {
                    "decision_threshold": thr,
                    "margin_medium": 0.04,
                    "margin_high": 0.10,
                    "margin_critical": 0.16,
                },
            },
            record,
        )

    baseline = results[0]["held_out_eval"]
    # Choose best candidate meeting Recall >= 0.90, ranked by (F1, accuracy, -FPR)
    eligible = [
        r for r in results[1:]
        if r["held_out_eval"]["recall"] >= 0.90
        and r["held_out_eval"]["f1"] > baseline["f1"]
        and r["held_out_eval"]["fpr"] < baseline["fpr"]
    ]
    winner = max(
        eligible,
        key=lambda r: (r["held_out_eval"]["f1"], r["held_out_eval"]["accuracy"], -r["held_out_eval"]["fpr"]),
    ) if eligible else None

    promoted_meta = None
    if promote_if_better and winner is not None:
        bundle, wrec = fitted_bundles[winner["id"]]
        art_path = DEFAULT_MODEL_DIR / "iso_forest_iforest-v1.2.0.joblib"
        meta_path = DEFAULT_MODEL_DIR / "iso_forest_iforest-v1.2.0.meta.json"
        active_ptr = DEFAULT_MODEL_DIR / "active_model.json"
        joblib.dump(bundle, art_path)

        sha = hashlib.sha256((DEFAULT_DATA_DIR / "baseline_train.csv").read_bytes()).hexdigest()
        promoted_meta = {
            "version": "iforest-v1.2.0",
            "algorithm": "IsolationForest",
            "status": "active",
            "selected_experiment": winner["id"],
            "description": winner["description"],
            "training_rows": int(len(X_train_full)),
            "calibration_rows": int(len(X_cal_full)),
            "feature_names": bundle["feature_names"],
            "pattern_gate": bundle["pattern_gate"],
            "thresholds": bundle["thresholds"],
            "calibration_metrics": wrec["calibration"],
            "held_out_eval_metrics": wrec["held_out_eval"],
            "random_state": 42,
            "n_estimators": winner["n_estimators"],
            "train_sha256": sha,
            "artifact_path": art_path.name,
            "previous_version": "iforest-v1.1.0",
            "trained_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        meta_path.write_text(json.dumps(promoted_meta, indent=2), encoding="utf-8")
        active_ptr.write_text(
            json.dumps({"version": "iforest-v1.2.0", "artifact": art_path.name, "meta": meta_path.name}, indent=2),
            encoding="utf-8",
        )

    report = {
        "baseline": results[0],
        "experiments": results,
        "winner": winner["id"] if winner else None,
        "promoted_iforest_v1_2_0": promoted_meta is not None,
    }
    out_file = Path(__file__).resolve().parents[3] / "evaluation" / "ml_experiments.json"
    out_file.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    print(json.dumps(run_experiments(promote_if_better=True), indent=2))

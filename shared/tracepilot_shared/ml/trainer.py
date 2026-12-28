"""Reproducible Isolation Forest training, F1 threshold calibration, versioning, and persistence."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

from .datasets import DEFAULT_DATA_DIR, generate_anomaly_datasets
from .features import FEATURE_NAMES, validate_feature_frame

DEFAULT_MODEL_DIR = Path(__file__).resolve().parents[3] / "ml_models"
DEFAULT_MODEL_VERSION = "iforest-v1.1.0"
MIN_BASELINE_ROWS = 8


def _binary_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, Any]:
    tp = int(np.sum((y_true == 1) & (y_pred == 1)))
    tn = int(np.sum((y_true == 0) & (y_pred == 0)))
    fp = int(np.sum((y_true == 0) & (y_pred == 1)))
    fn = int(np.sum((y_true == 1) & (y_pred == 0)))
    precision = tp / max(1, tp + fp)
    recall = tp / max(1, tp + fn)
    f1 = (2 * precision * recall) / max(1e-9, precision + recall)
    accuracy = (tp + tn) / max(1, len(y_true))
    fpr = fp / max(1, fp + tn)
    fnr = fn / max(1, fn + tp)
    return {
        "tp": tp,
        "tn": tn,
        "fp": fp,
        "fn": fn,
        "accuracy": round(accuracy, 4),
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "fpr": round(fpr, 4),
        "fnr": round(fnr, 4),
    }


def calibrate_threshold(
    scores: np.ndarray,
    y_true: np.ndarray,
    max_fpr: float = 0.08,
) -> tuple[float, dict[str, Any]]:
    """Grid-search decision_function threshold on the calibration set.

    Maximizes F1 subject to FPR <= max_fpr (falling back to best unconstrained F1 if infeasible).
    """
    if len(scores) == 0:
        return 0.0, _binary_metrics(np.array([]), np.array([]))
    candidates = np.linspace(float(np.min(scores)), float(np.max(scores)), 241)
    best_constrained = None
    best_unconstrained = None
    for thr in candidates:
        preds = (scores < thr).astype(int)
        m = _binary_metrics(y_true, preds)
        key = (m["f1"], m["recall"], -m["fpr"])
        if best_unconstrained is None or key > best_unconstrained[0]:
            best_unconstrained = (key, float(thr), m)
        if m["fpr"] <= max_fpr:
            if best_constrained is None or key > best_constrained[0]:
                best_constrained = (key, float(thr), m)
    chosen = best_constrained if best_constrained is not None else best_unconstrained
    assert chosen is not None
    return round(chosen[1], 6), chosen[2]


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def train_and_calibrate_model(
    *,
    train_csv: Path | None = None,
    calibration_csv: Path | None = None,
    model_dir: Path | None = None,
    model_version: str = DEFAULT_MODEL_VERSION,
    random_state: int = 42,
    n_estimators: int = 200,
) -> dict[str, Any]:
    """Train StandardScaler + IsolationForest on healthy baseline only, calibrate on calibration CSV, and persist."""
    target_dir = Path(model_dir) if model_dir else DEFAULT_MODEL_DIR
    target_dir.mkdir(parents=True, exist_ok=True)

    if train_csv is None or calibration_csv is None:
        paths = generate_anomaly_datasets(DEFAULT_DATA_DIR)
        train_csv = train_csv or Path(paths["train_csv"])
        calibration_csv = calibration_csv or Path(paths["calibration_csv"])

    train_raw = pd.read_csv(train_csv)
    if "label" in train_raw.columns:
        train_raw = train_raw[train_raw["label"] == 0]
    if len(train_raw) < MIN_BASELINE_ROWS:
        raise ValueError(f"Insufficient healthy baseline rows ({len(train_raw)} < {MIN_BASELINE_ROWS}).")

    X_train = validate_feature_frame(train_raw[FEATURE_NAMES])
    scaler = StandardScaler()
    X_train_scaled = scaler.fit_transform(X_train.to_numpy(dtype=float))

    model = IsolationForest(
        n_estimators=n_estimators,
        max_samples="auto",
        contamination="auto",
        random_state=random_state,
    )
    model.fit(X_train_scaled)

    # Calibrate threshold strictly on separate calibration set
    cal_raw = pd.read_csv(calibration_csv)
    if "label" not in cal_raw.columns:
        raise ValueError("Calibration dataset must contain a 'label' column (0=healthy, 1=anomaly).")
    X_cal = validate_feature_frame(cal_raw[FEATURE_NAMES])
    y_cal = cal_raw["label"].astype(int).to_numpy()
    cal_scores = model.decision_function(scaler.transform(X_cal.to_numpy(dtype=float)))
    threshold, cal_metrics = calibrate_threshold(cal_scores, y_cal)

    # Baseline score quantiles for transparency
    train_scores = model.decision_function(X_train_scaled)
    thresholds = {
        "decision_threshold": threshold,
        "train_score_p05": round(float(np.percentile(train_scores, 5)), 6),
        "train_score_median": round(float(np.median(train_scores)), 6),
        "margin_medium": 0.04,
        "margin_high": 0.10,
        "margin_critical": 0.16,
    }

    artifact_path = target_dir / f"iso_forest_{model_version}.joblib"
    meta_path = target_dir / f"iso_forest_{model_version}.meta.json"
    active_ptr = target_dir / "active_model.json"

    bundle = {
        "model_version": model_version,
        "algorithm": "IsolationForest",
        "feature_names": FEATURE_NAMES,
        "scaler": scaler,
        "model": model,
        "thresholds": thresholds,
    }
    joblib.dump(bundle, artifact_path)

    metadata = {
        "version": model_version,
        "algorithm": "IsolationForest",
        "status": "active",
        "training_rows": int(len(X_train)),
        "calibration_rows": int(len(X_cal)),
        "feature_names": FEATURE_NAMES,
        "thresholds": thresholds,
        "calibration_metrics": cal_metrics,
        "random_state": random_state,
        "n_estimators": n_estimators,
        "train_sha256": _sha256_file(train_csv),
        "artifact_path": artifact_path.name,
        "trained_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    meta_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    active_ptr.write_text(json.dumps({"version": model_version, "artifact": artifact_path.name, "meta": meta_path.name}, indent=2), encoding="utf-8")
    return metadata


def load_model_bundle(model_dir: Path | None = None, model_version: Optional[str] = None) -> Optional[dict[str, Any]]:
    """Safely load a persisted model bundle. Returns None if missing or corrupt."""
    target_dir = Path(model_dir) if model_dir else DEFAULT_MODEL_DIR
    try:
        if model_version:
            art_path = target_dir / f"iso_forest_{model_version}.joblib"
        else:
            ptr_path = target_dir / "active_model.json"
            if not ptr_path.exists():
                return None
            ptr = json.loads(ptr_path.read_text(encoding="utf-8"))
            art_path = target_dir / ptr["artifact"]
        if not art_path.exists():
            return None
        bundle = joblib.load(art_path)
        if not isinstance(bundle, dict) or "model" not in bundle or "scaler" not in bundle:
            return None
        return bundle
    except Exception:
        return None


if __name__ == "__main__":
    print(json.dumps(train_and_calibrate_model(), indent=2))

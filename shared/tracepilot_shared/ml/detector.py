"""Cached Isolation Forest anomaly detector with severity rules, explanations, and safe fallback."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

import numpy as np

from .features import FEATURE_NAMES, build_incident_feature_frame, engineer_window_features, validate_feature_frame
from .severity import (
    SEVERITY_RANK,
    SEVERITY_RULES_DOC,
    build_anomaly_recommendations,
    classify_anomaly_severity,
    detect_anomaly_patterns,
)
from .trainer import DEFAULT_MODEL_DIR, load_model_bundle

_DETECTOR_CACHE: dict[str, "AnomalyDetector"] = {}


class AnomalyDetector:
    """Thread-safe scoring wrapper over a persisted StandardScaler + IsolationForest bundle."""

    def __init__(self, bundle: Optional[dict[str, Any]]) -> None:
        self.bundle = bundle
        self.available = bundle is not None
        self.model_version = str(bundle["model_version"]) if bundle else None
        self.algorithm = str(bundle.get("algorithm", "IsolationForest")) if bundle else "IsolationForest"
        self.decision_threshold = float((bundle or {}).get("thresholds", {}).get("decision_threshold", 0.0))
        self.pattern_gate = bool((bundle or {}).get("pattern_gate", False))

    def score_feature_frame(self, feature_df) -> list[dict[str, Any]]:
        """Score a feature DataFrame and return per-row anomaly flag, raw score, severity, and patterns."""
        clean = validate_feature_frame(feature_df)
        if not self.available or clean.empty:
            return []

        scaler = self.bundle["scaler"]  # type: ignore[index]
        model = self.bundle["model"]  # type: ignore[index]
        feature_cols = list(self.bundle.get("feature_names") or FEATURE_NAMES)  # type: ignore[union-attr]
        X_scaled = scaler.transform(clean[feature_cols].to_numpy(dtype=float))
        raw_scores = model.decision_function(X_scaled)

        results: list[dict[str, Any]] = []
        for idx in range(len(clean)):
            row_feats = {col: round(float(clean.iloc[idx][col]), 4) for col in FEATURE_NAMES}
            score = round(float(raw_scores[idx]), 4)
            patterns = detect_anomaly_patterns(row_feats) if score < self.decision_threshold else []
            is_anom = bool(score < self.decision_threshold and (len(patterns) > 0 if self.pattern_gate else True))
            sev = classify_anomaly_severity(
                is_anomaly=is_anom,
                score=score,
                threshold=self.decision_threshold,
                features=row_feats,
            )
            results.append(
                {
                    "anomaly_flag": is_anom,
                    "anomaly_score": score,
                    "severity": sev,
                    "patterns": patterns if is_anom else [],
                    "features": row_feats,
                }
            )
        return results


def get_default_detector(model_dir: Path | None = None, force_reload: bool = False) -> AnomalyDetector:
    """Return cached AnomalyDetector instance for performance (avoids reloading joblib on every job)."""
    target_dir = str((Path(model_dir) if model_dir else DEFAULT_MODEL_DIR).resolve())
    if not force_reload and target_dir in _DETECTOR_CACHE:
        return _DETECTOR_CACHE[target_dir]
    det = AnomalyDetector(load_model_bundle(Path(target_dir)))
    _DETECTOR_CACHE[target_dir] = det
    return det


def score_incident_anomalies(
    *,
    attempts: list[Any],
    timeline: list[Any],
    pcap_summary: Optional[dict[str, Any]] = None,
    detector: Optional[AnomalyDetector] = None,
) -> dict[str, Any]:
    """Run full ML anomaly detection for one incident window.

    Returns dict with: updated_timeline, summary_dict, window_records, incident_features.
    Never modifies classification labels.
    """
    det = detector if detector is not None else get_default_detector()
    if not det.available:
        return {
            "available": False,
            "model_version": None,
            "status": "Baseline unavailable",
            "severity": None,
            "anomaly_count": 0,
            "max_anomaly_score": None,
            "mean_anomaly_score": None,
            "flagged_minutes": [],
            "patterns": [],
            "explanation": "Baseline unavailable. Train or load a healthy baseline Isolation Forest model to enable ML anomaly scoring.",
            "recommendations": [],
            "note": "Baseline unavailable. Raw anomaly detection is isolated from deterministic failure classification.",
            "severity_rules": SEVERITY_RULES_DOC,
            "updated_timeline": timeline,
            "window_records": [],
            "incident_features": {},
        }

    labels, feat_df = engineer_window_features(attempts, pcap_summary=pcap_summary)
    if feat_df.empty:
        return {
            "available": True,
            "model_version": det.model_version,
            "status": "No traffic windows to score",
            "severity": None,
            "anomaly_count": 0,
            "max_anomaly_score": None,
            "mean_anomaly_score": None,
            "flagged_minutes": [],
            "patterns": [],
            "explanation": "No valid attempts were present inside the selected time window.",
            "recommendations": [],
            "note": "Scores are signed Isolation Forest boundary distances (not probabilities).",
            "severity_rules": SEVERITY_RULES_DOC,
            "updated_timeline": timeline,
            "window_records": [],
            "incident_features": {},
        }

    scored = det.score_feature_frame(feat_df)
    by_label = {lbl: s for lbl, s in zip(labels, scored)}

    flagged_minutes: list[str] = []
    all_patterns: list[str] = []
    highest_sev: Optional[str] = None
    scores_list: list[float] = []
    window_records: list[dict[str, Any]] = []

    for lbl, s in zip(labels, scored):
        scores_list.append(s["anomaly_score"])
        if s["anomaly_flag"]:
            flagged_minutes.append(lbl)
            for p in s["patterns"]:
                if p not in all_patterns:
                    all_patterns.append(p)
            sev = s["severity"]
            if sev and (highest_sev is None or SEVERITY_RANK[sev] > SEVERITY_RANK[highest_sev]):
                highest_sev = sev
        window_records.append({"minute_label": lbl, **s})

    # Attach anomaly flags & scores back to timeline buckets without mutating classification
    updated_timeline = []
    for b in timeline:
        hit = by_label.get(b.label)
        if hit:
            updated_timeline.append(
                b.model_copy(
                    update={
                        "anomaly_flag": hit["anomaly_flag"],
                        "anomaly_score": hit["anomaly_score"],
                        "anomaly_severity": hit["severity"],
                    }
                )
            )
        else:
            updated_timeline.append(b)

    incident_feats = build_incident_feature_frame(feat_df)
    anom_count = len(flagged_minutes)
    max_anom_score = round(float(np.min(scores_list)), 4) if scores_list else None  # most anomalous (lowest signed score)
    mean_score = round(float(np.mean(scores_list)), 4) if scores_list else None

    if anom_count > 0:
        status = f"{anom_count} unusual window(s) detected ({highest_sev})"
        pat_txt = ", ".join(p.replace("_", " ") for p in all_patterns) if all_patterns else "multivariate deviation"
        explanation = (
            f"Isolation Forest model {det.model_version} flagged {anom_count} of {len(labels)} minute window(s) "
            f"({', '.join(flagged_minutes[:6])}) with peak severity {highest_sev}. "
            f"Observed statistical pattern(s): {pat_txt}. "
            f"Lowest signed decision score was {max_anom_score} against calibrated threshold {det.decision_threshold:.4f} "
            "(decision scores are boundary distances, not probabilities)."
        )
        recommendations = build_anomaly_recommendations(all_patterns, highest_sev)
    else:
        status = "No anomalies detected against baseline"
        explanation = (
            f"All {len(labels)} minute window(s) scored within the calibrated healthy baseline threshold "
            f"({det.decision_threshold:.4f}) using model {det.model_version}. "
            "Decision scores are boundary distances, not probabilities."
        )
        recommendations = []

    return {
        "available": True,
        "model_version": det.model_version,
        "status": status,
        "severity": highest_sev,
        "anomaly_count": anom_count,
        "max_anomaly_score": max_anom_score,
        "mean_anomaly_score": mean_score,
        "flagged_minutes": flagged_minutes,
        "patterns": all_patterns,
        "explanation": explanation,
        "recommendations": recommendations,
        "note": "Scores are signed Isolation Forest boundary distances (not probabilities), isolated from deterministic classification.",
        "severity_rules": SEVERITY_RULES_DOC,
        "updated_timeline": updated_timeline,
        "window_records": window_records,
        "incident_features": incident_feats,
    }

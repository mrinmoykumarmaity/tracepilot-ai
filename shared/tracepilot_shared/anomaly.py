"""P1 Isolation Forest timeline anomaly highlighter (strictly isolated from failure classification)."""

from __future__ import annotations

from typing import Optional

from .schemas import AnomalySummary, MinuteBucketCount


def detect_timeline_anomalies(
    timeline: list[MinuteBucketCount],
    baseline_windows: Optional[list[tuple[int, float, float]]] = None,
) -> tuple[list[MinuteBucketCount], AnomalySummary]:
    """Highlight unusual minute windows using Isolation Forest when a healthy baseline exists.

    With no baseline (fewer than 8 healthy baseline points), displays 'Baseline unavailable'
    and leaves the timeline and classification unchanged.
    """
    if not baseline_windows or len(baseline_windows) < 8:
        return (
            timeline,
            AnomalySummary(
                available=False,
                status="Baseline unavailable",
                flagged_minutes=[],
                method="IsolationForest",
                note="Baseline unavailable. At least 8 healthy reference minute windows are required to score spikes. Failure classification is unchanged.",
            ),
        )

    try:
        import numpy as np
        from sklearn.ensemble import IsolationForest
    except ImportError:
        return (
            timeline,
            AnomalySummary(
                available=False,
                status="Baseline unavailable",
                flagged_minutes=[],
                method="IsolationForest",
                note="Anomaly scoring library (scikit-learn) is not installed. Failure classification is unchanged.",
            ),
        )

    base_arr = np.array(baseline_windows, dtype=float)
    clf = IsolationForest(n_estimators=100, contamination=0.05, random_state=42)
    clf.fit(base_arr)

    flagged: list[str] = []
    updated: list[MinuteBucketCount] = []
    for bucket in timeline:
        if bucket.attempts == 0:
            updated.append(bucket)
            continue
        med_lat = bucket.median_latency_ms if bucket.median_latency_ms is not None else 0.0
        vec = np.array([[float(bucket.attempts), float(bucket.failure_rate_pct), float(med_lat)]], dtype=float)
        pred = int(clf.predict(vec)[0])
        score = round(float(clf.decision_function(vec)[0]), 4)
        is_anom = pred == -1
        if is_anom:
            flagged.append(bucket.label)
        updated.append(bucket.model_copy(update={"anomaly_flag": is_anom, "anomaly_score": score}))

    status = f"{len(flagged)} unusual window(s) detected" if flagged else "No anomalies detected against baseline"
    return (
        updated,
        AnomalySummary(
            available=True,
            status=status,
            flagged_minutes=flagged,
            method="IsolationForest",
            anomaly_count=len(flagged),
            note="Anomaly scores are exploratory signed boundary distances (not probabilities), isolated from the deterministic failure classifier.",
        ),
    )

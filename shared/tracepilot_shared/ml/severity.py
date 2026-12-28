"""Transparent 4-level anomaly severity classification, pattern detection, and recommendations.

Important: Raw Isolation Forest decision scores are signed distances to the decision boundary,
NOT probabilities. Severity labels reflect deterministic, auditable thresholds.
"""

from __future__ import annotations

from typing import Literal, Optional

SeverityLevel = Literal["Low", "Medium", "High", "Critical"]

SEVERITY_RANK: dict[str, int] = {"Low": 1, "Medium": 2, "High": 3, "Critical": 4}

SEVERITY_RULES_DOC = (
    "Critical: error_rate >= 0.50 or connection_failure_freq >= 0.40 or score_margin >= 0.16; "
    "High: error_rate >= 0.25 or latency_spike_ratio >= 4.0 or volume_change_ratio >= 3.5 or score_margin >= 0.10; "
    "Medium: error_rate >= 0.10 or latency_spike_ratio >= 2.5 or volume_change_ratio >= 2.0 or score_margin >= 0.04; "
    "Low: flagged anomalous by Isolation Forest below Medium thresholds."
)


def classify_anomaly_severity(
    *,
    is_anomaly: bool,
    score: float,
    threshold: float,
    features: dict[str, float],
) -> Optional[SeverityLevel]:
    """Assign transparent severity (Low/Medium/High/Critical) for anomalous windows only."""
    if not is_anomaly:
        return None

    margin = max(0.0, float(threshold) - float(score))
    error_rate = float(features.get("error_rate", 0.0))
    conn_fail = float(features.get("connection_failure_freq", 0.0))
    lat_spike = float(features.get("latency_spike_ratio", 1.0))
    vol_ratio = float(features.get("volume_change_ratio", 1.0))

    if error_rate >= 0.50 or conn_fail >= 0.40 or margin >= 0.16:
        return "Critical"
    if error_rate >= 0.25 or lat_spike >= 4.0 or vol_ratio >= 3.5 or margin >= 0.10:
        return "High"
    if error_rate >= 0.10 or lat_spike >= 2.5 or vol_ratio >= 2.0 or margin >= 0.04:
        return "Medium"
    return "Low"


def detect_anomaly_patterns(features: dict[str, float]) -> list[str]:
    """Identify specific observable statistical patterns contributing to an anomaly flag."""
    patterns: list[str] = []
    if float(features.get("volume_change_ratio", 1.0)) >= 2.0 or float(features.get("request_frequency_rpm", 0.0)) >= 80.0:
        patterns.append("traffic_spike")
    if float(features.get("error_rate", 0.0)) >= 0.10:
        patterns.append("error_rate_spike")
    if float(features.get("p95_latency_ms", 0.0)) >= 1000.0 or float(features.get("latency_spike_ratio", 1.0)) >= 2.5:
        patterns.append("latency_spike")
    if float(features.get("connection_failure_freq", 0.0)) >= 0.08 or float(features.get("pcap_reset_count", 0.0)) >= 5.0:
        patterns.append("connection_failure_spike")
    if (
        float(features.get("status_4xx_share", 0.0)) >= 0.15
        or float(features.get("status_429_share", 0.0)) >= 0.10
        or float(features.get("status_401_share", 0.0)) >= 0.10
    ):
        patterns.append("unusual_api_usage")
    return patterns


def build_anomaly_recommendations(patterns: list[str], severity: Optional[str]) -> list[str]:
    """Produce concise, evidence-grounded troubleshooting actions keyed strictly on detected patterns."""
    if not patterns and not severity:
        return []
    recs: list[str] = []
    mapping = {
        "traffic_spike": "Inspect caller concurrency, autoscaling events, and upstream burst protection during the flagged minute(s).",
        "error_rate_spike": "Cross-check flagged minute evidence rows against the deterministic root-cause classification and runbook checks.",
        "latency_spike": "Review downstream dependency timings, client timeout budgets, and p95 latency tail distribution.",
        "connection_failure_spike": "Verify DNS resolution, listener availability, TLS certificate validity, and TCP reset counts in PCAP metadata.",
        "unusual_api_usage": "Audit API key rotation, rate-limit quotas (HTTP 429), and unexpected 4xx client retry storms.",
    }
    for pat in patterns:
        if pat in mapping:
            recs.append(mapping[pat])
    if not recs and severity:
        recs.append("Inspect raw evidence rows in the flagged minute window to determine whether the deviation reflects benign load shift.")
    return recs

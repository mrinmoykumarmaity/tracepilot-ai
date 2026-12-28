"""Pandas + NumPy feature engineering for TracePilot incident & minute-window anomaly detection."""

from __future__ import annotations

from typing import Any, Iterable, Optional

import numpy as np
import pandas as pd

FEATURE_NAMES: list[str] = [
    "request_frequency_rpm",
    "error_rate",
    "avg_latency_ms",
    "median_latency_ms",
    "p95_latency_ms",
    "status_4xx_share",
    "status_5xx_share",
    "status_429_share",
    "status_401_share",
    "status_503_share",
    "volume_change_ratio",
    "latency_spike_ratio",
    "connection_failure_freq",
    "pcap_reset_count",
    "pcap_retransmit_count",
    "pcap_packet_rate",
]

CONNECTION_ERROR_CODES = frozenset(
    {"TIMEOUT", "DNS_NXDOMAIN", "ECONNREFUSED", "CERT_VERIFY_FAILED", "POOL_TIMEOUT"}
)


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        f = float(val)
        return f if np.isfinite(f) else default
    except (TypeError, ValueError):
        return default


def validate_feature_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Validate and sanitize a feature DataFrame so all FEATURE_NAMES exist and are finite floats."""
    if df is None or not isinstance(df, pd.DataFrame):
        raise ValueError("Feature dataset must be a pandas DataFrame.")
    if df.empty:
        return pd.DataFrame(columns=FEATURE_NAMES, dtype=float)

    out = pd.DataFrame(index=df.index)
    for col in FEATURE_NAMES:
        if col in df.columns:
            series = pd.to_numeric(df[col], errors="coerce").fillna(0.0).astype(float)
        else:
            series = pd.Series(0.0, index=df.index, dtype=float)
        arr = np.nan_to_num(series.to_numpy(dtype=float), nan=0.0, posinf=0.0, neginf=0.0)
        # Keep rates/shares bounded cleanly in [0, 1]
        if col in (
            "error_rate",
            "status_4xx_share",
            "status_5xx_share",
            "status_429_share",
            "status_401_share",
            "status_503_share",
            "connection_failure_freq",
        ):
            arr = np.clip(arr, 0.0, 1.0)
        else:
            arr = np.clip(arr, 0.0, 1e9)
        out[col] = arr
    return out


def _extract_pcap_window_stats(pcap_summary: Optional[dict[str, Any]], total_windows: int) -> tuple[float, float, float]:
    """Derive safe per-window PCAP flow statistics when a classic PCAP file is attached."""
    if not pcap_summary:
        return 0.0, 0.0, 0.0
    denom = max(1, total_windows)
    resets = _safe_float(pcap_summary.get("rst_count") or pcap_summary.get("resets"), 0.0) / denom
    retrans = _safe_float(pcap_summary.get("retransmit_count") or pcap_summary.get("retransmits"), 0.0) / denom
    retained = _safe_float(pcap_summary.get("packets_retained") or pcap_summary.get("pcap_packets_retained"), 0.0) / denom
    return round(resets, 3), round(retrans, 3), round(retained, 3)


def engineer_window_features(
    attempts: Iterable[Any],
    pcap_summary: Optional[dict[str, Any]] = None,
) -> tuple[list[str], pd.DataFrame]:
    """Group redacted attempt objects/dicts into minute windows and compute all 16 ML features.

    Returns (minute_labels, sanitized_feature_dataframe).
    """
    rows: list[dict[str, Any]] = []
    for att in attempts:
        if isinstance(att, dict):
            rows.append(
                {
                    "minute_bucket": str(att.get("minute_bucket") or att.get("minute") or "unknown"),
                    "status": att.get("status"),
                    "error_code": att.get("error_code"),
                    "latency_ms": att.get("latency_ms"),
                    "is_failure": bool(att.get("is_failure", False)),
                }
            )
        else:
            rows.append(
                {
                    "minute_bucket": str(getattr(att, "minute_bucket", "unknown")),
                    "status": getattr(att, "status", None),
                    "error_code": getattr(att, "error_code", None),
                    "latency_ms": getattr(att, "latency_ms", None),
                    "is_failure": bool(getattr(att, "is_failure", False)),
                }
            )

    if not rows:
        return [], pd.DataFrame(columns=FEATURE_NAMES, dtype=float)

    raw_df = pd.DataFrame(rows)
    grouped_keys = sorted(raw_df["minute_bucket"].unique().tolist())
    pcap_rst, pcap_retx, pcap_rate = _extract_pcap_window_stats(pcap_summary, len(grouped_keys))

    counts_per_min = raw_df.groupby("minute_bucket").size().astype(float)
    median_vol = float(np.median(counts_per_min.to_numpy(dtype=float))) if len(counts_per_min) else 1.0
    baseline_vol = max(1.0, median_vol)

    feature_rows: list[dict[str, float]] = []
    labels: list[str] = []

    for minute_key in grouped_keys:
        grp = raw_df[raw_df["minute_bucket"] == minute_key]
        n = int(len(grp))
        if n == 0:
            continue

        # Derive clean HH:MM label matching timeline chart
        if "T" in minute_key and len(minute_key) >= 16:
            label = minute_key[11:16]
        else:
            label = minute_key[-5:] if len(minute_key) >= 5 else minute_key
        labels.append(label)

        statuses = pd.to_numeric(grp["status"], errors="coerce")
        err_codes = grp["error_code"].fillna("").astype(str).str.upper()
        latencies = pd.to_numeric(grp["latency_ms"], errors="coerce").dropna().to_numpy(dtype=float)

        failures = int(grp["is_failure"].sum())
        error_rate = failures / n
        s4xx = int(((statuses >= 400) & (statuses < 500)).sum()) / n
        s5xx = int(((statuses >= 500) & (statuses < 600)).sum()) / n
        s429 = int((statuses == 429).sum()) / n
        s401 = int((statuses == 401).sum()) / n
        s503 = int((statuses == 503).sum()) / n
        conn_fail = int(err_codes.isin(CONNECTION_ERROR_CODES).sum()) / n

        if len(latencies) > 0:
            avg_lat = float(np.mean(latencies))
            med_lat = float(np.median(latencies))
            p95_lat = float(np.percentile(latencies, 95))
            lat_spike = p95_lat / max(1.0, med_lat)
        else:
            avg_lat = 0.0
            med_lat = 0.0
            p95_lat = 0.0
            lat_spike = 1.0

        vol_ratio = n / baseline_vol

        feature_rows.append(
            {
                "request_frequency_rpm": float(n),
                "error_rate": round(error_rate, 6),
                "avg_latency_ms": round(avg_lat, 3),
                "median_latency_ms": round(med_lat, 3),
                "p95_latency_ms": round(p95_lat, 3),
                "status_4xx_share": round(s4xx, 6),
                "status_5xx_share": round(s5xx, 6),
                "status_429_share": round(s429, 6),
                "status_401_share": round(s401, 6),
                "status_503_share": round(s503, 6),
                "volume_change_ratio": round(vol_ratio, 4),
                "latency_spike_ratio": round(lat_spike, 4),
                "connection_failure_freq": round(conn_fail, 6),
                "pcap_reset_count": pcap_rst,
                "pcap_retransmit_count": pcap_retx,
                "pcap_packet_rate": pcap_rate,
            }
        )

    feat_df = validate_feature_frame(pd.DataFrame(feature_rows, columns=FEATURE_NAMES))
    return labels, feat_df


def build_incident_feature_frame(window_features: pd.DataFrame) -> dict[str, float]:
    """Compute incident-level summary statistics across all minute windows."""
    clean = validate_feature_frame(window_features)
    if clean.empty:
        return {col: 0.0 for col in FEATURE_NAMES}

    summary: dict[str, float] = {}
    for col in FEATURE_NAMES:
        arr = clean[col].to_numpy(dtype=float)
        if col in ("p95_latency_ms", "volume_change_ratio", "latency_spike_ratio", "request_frequency_rpm"):
            summary[col] = round(float(np.max(arr)), 4)
        else:
            summary[col] = round(float(np.mean(arr)), 4)
    return summary

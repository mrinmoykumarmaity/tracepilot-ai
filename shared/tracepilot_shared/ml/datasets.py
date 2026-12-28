"""Seeded, strictly disjoint dataset generators for anomaly model training, calibration, and evaluation.

Zero data leakage invariant:
- Training baseline (seed 41001): healthy-only windows (TRAIN-0001..TRAIN-0240)
- Calibration set   (seed 42002): 60 healthy + 60 anomalous windows (CAL-0001..CAL-0120)
- Held-out eval set (seed 43003): 100 healthy + 100 anomalous windows (EVAL-0001..EVAL-0200)
"""

from __future__ import annotations

import json
import random
from pathlib import Path

import pandas as pd

from .features import FEATURE_NAMES, validate_feature_frame

DEFAULT_DATA_DIR = Path(__file__).resolve().parents[3] / "ml_data"


def _sample_healthy_row(rng: random.Random, window_id: str) -> dict:
    rpm = rng.uniform(18.0, 48.0)
    err = rng.uniform(0.0, 0.025)
    med_lat = rng.uniform(90.0, 220.0)
    avg_lat = med_lat * rng.uniform(1.02, 1.18)
    p95_lat = med_lat * rng.uniform(1.25, 1.75)
    s4xx = rng.uniform(0.0, min(0.02, err))
    s5xx = max(0.0, err - s4xx)
    return {
        "window_id": window_id,
        "label": 0,
        "pattern": "healthy",
        "request_frequency_rpm": round(rpm, 2),
        "error_rate": round(err, 5),
        "avg_latency_ms": round(avg_lat, 2),
        "median_latency_ms": round(med_lat, 2),
        "p95_latency_ms": round(p95_lat, 2),
        "status_4xx_share": round(s4xx, 5),
        "status_5xx_share": round(s5xx, 5),
        "status_429_share": round(rng.uniform(0.0, min(0.01, s4xx)), 5),
        "status_401_share": round(rng.uniform(0.0, min(0.01, s4xx)), 5),
        "status_503_share": round(rng.uniform(0.0, min(0.01, s5xx)), 5),
        "volume_change_ratio": round(rng.uniform(0.75, 1.35), 4),
        "latency_spike_ratio": round(p95_lat / max(1.0, med_lat), 4),
        "connection_failure_freq": round(rng.uniform(0.0, 0.01), 5),
        "pcap_reset_count": round(rng.uniform(0.0, 1.0), 2),
        "pcap_retransmit_count": round(rng.uniform(0.0, 2.0), 2),
        "pcap_packet_rate": round(rng.uniform(0.0, 25.0), 2),
    }


def _sample_anomalous_row(rng: random.Random, window_id: str, pattern: str) -> dict:
    row = _sample_healthy_row(rng, window_id)
    row["label"] = 1
    row["pattern"] = pattern

    if pattern == "traffic_spike":
        rpm = rng.uniform(110.0, 260.0)
        row["request_frequency_rpm"] = round(rpm, 2)
        row["volume_change_ratio"] = round(rng.uniform(2.8, 6.5), 4)
        row["pcap_packet_rate"] = round(rng.uniform(60.0, 180.0), 2)
        row["error_rate"] = round(rng.uniform(0.05, 0.30), 5)
    elif pattern == "error_rate_spike":
        err = rng.uniform(0.28, 0.90)
        row["error_rate"] = round(err, 5)
        s503 = err * rng.uniform(0.5, 0.9)
        row["status_5xx_share"] = round(s503, 5)
        row["status_503_share"] = round(s503, 5)
        row["status_4xx_share"] = round(max(0.0, err - s503), 5)
    elif pattern == "latency_spike":
        med_lat = rng.uniform(250.0, 700.0)
        p95_lat = med_lat * rng.uniform(3.2, 7.5)
        row["median_latency_ms"] = round(med_lat, 2)
        row["avg_latency_ms"] = round(med_lat * rng.uniform(1.6, 2.8), 2)
        row["p95_latency_ms"] = round(p95_lat, 2)
        row["latency_spike_ratio"] = round(p95_lat / max(1.0, med_lat), 4)
    elif pattern == "connection_failure_spike":
        cf = rng.uniform(0.20, 0.85)
        row["connection_failure_freq"] = round(cf, 5)
        row["error_rate"] = round(max(row["error_rate"], cf), 5)
        row["pcap_reset_count"] = round(rng.uniform(8.0, 35.0), 2)
        row["pcap_retransmit_count"] = round(rng.uniform(6.0, 28.0), 2)
    elif pattern == "unusual_api_usage":
        s429 = rng.uniform(0.18, 0.72)
        s401 = rng.uniform(0.05, 0.25)
        row["status_429_share"] = round(s429, 5)
        row["status_401_share"] = round(s401, 5)
        row["status_4xx_share"] = round(min(1.0, s429 + s401), 5)
        row["error_rate"] = round(min(1.0, s429 + s401), 5)
    return row


ANOMALY_PATTERNS = (
    "traffic_spike",
    "error_rate_spike",
    "latency_spike",
    "connection_failure_spike",
    "unusual_api_usage",
)


def generate_anomaly_datasets(out_dir: Path | None = None) -> dict[str, str]:
    """Generate disjoint training, calibration, and held-out evaluation CSV datasets."""
    target = Path(out_dir) if out_dir else DEFAULT_DATA_DIR
    target.mkdir(parents=True, exist_ok=True)

    # 1. Healthy-only training baseline (seed 41001, 240 windows)
    rng_train = random.Random(41001)
    train_rows = [_sample_healthy_row(rng_train, f"TRAIN-{i:04d}") for i in range(1, 241)]
    train_df = pd.DataFrame(train_rows)
    train_path = target / "baseline_train.csv"
    train_df.to_csv(train_path, index=False)

    # 2. Calibration set (seed 42002, 60 healthy + 60 anomalous = 120 windows)
    rng_cal = random.Random(42002)
    cal_rows = [_sample_healthy_row(rng_cal, f"CAL-{i:04d}") for i in range(1, 61)]
    for i in range(61, 121):
        pat = ANOMALY_PATTERNS[(i - 61) % len(ANOMALY_PATTERNS)]
        cal_rows.append(_sample_anomalous_row(rng_cal, f"CAL-{i:04d}", pat))
    cal_df = pd.DataFrame(cal_rows)
    cal_path = target / "calibration.csv"
    cal_df.to_csv(cal_path, index=False)

    # 3. Held-out evaluation set (seed 43003, 100 healthy + 100 anomalous = 200 windows)
    rng_eval = random.Random(43003)
    eval_rows = [_sample_healthy_row(rng_eval, f"EVAL-{i:04d}") for i in range(1, 101)]
    for i in range(101, 201):
        pat = ANOMALY_PATTERNS[(i - 101) % len(ANOMALY_PATTERNS)]
        eval_rows.append(_sample_anomalous_row(rng_eval, f"EVAL-{i:04d}", pat))
    eval_df = pd.DataFrame(eval_rows)
    eval_path = target / "eval_anomaly.csv"
    eval_df.to_csv(eval_path, index=False)

    # Validate zero NaN/inf across all generated splits
    for df in (train_df, cal_df, eval_df):
        _ = validate_feature_frame(df[FEATURE_NAMES])

    meta = {
        "train_seed": 41001,
        "calibration_seed": 42002,
        "evaluation_seed": 43003,
        "train_rows": len(train_df),
        "calibration_rows": len(cal_df),
        "evaluation_rows": len(eval_df),
        "features": FEATURE_NAMES,
        "patterns": list(ANOMALY_PATTERNS),
        "disjoint_verified": (
            set(train_df["window_id"]).isdisjoint(cal_df["window_id"])
            and set(train_df["window_id"]).isdisjoint(eval_df["window_id"])
            and set(cal_df["window_id"]).isdisjoint(eval_df["window_id"])
        ),
    }
    meta_path = target / "datasets_meta.json"
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")

    return {
        "train_csv": str(train_path),
        "calibration_csv": str(cal_path),
        "eval_csv": str(eval_path),
        "meta_json": str(meta_path),
    }


if __name__ == "__main__":
    print(json.dumps(generate_anomaly_datasets(), indent=2))

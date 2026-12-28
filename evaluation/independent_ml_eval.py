"""Phase 5.1 Independent ML Validation Suite (fresh unused seeds, frozen models, zero tuning).

Generates a brand-new 270-window independent test dataset across 9 categories (30 windows each):
1. healthy (label=0)
2. rate_limit_burst (label=1)
3. server_errors (label=1)
4. dns_failures (label=1)
5. high_latency (label=1)
6. mixed_incidents (label=1)
7. noisy_healthy (label=0 — stress test for FPR under realistic jitter!)
8. subtle_anomalies (label=1 — mild deviations near decision boundary!)
9. unseen_patterns (label=1 — combined auth-storm + TCP reset wave never seen in training!)

Evaluates frozen iforest-v1.1.0 (Phase 4) vs frozen iforest-v1.2.0 (Phase 5) on the EXACT SAME dataset.
Never retrains, tunes, or alters thresholds on this dataset.
"""

from __future__ import annotations

import json
import random
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "shared") not in sys.path:
    sys.path.insert(0, str(ROOT / "shared"))

from tracepilot_shared.ml.detector import AnomalyDetector
from tracepilot_shared.ml.features import FEATURE_NAMES, validate_feature_frame
from tracepilot_shared.ml.trainer import DEFAULT_MODEL_DIR, _binary_metrics, load_model_bundle

OUT_CSV = ROOT / "ml_data" / "independent_validation_v2.csv"
OUT_JSON = ROOT / "evaluation" / "independent_ml_validation.json"


def _base_healthy(rng: random.Random, wid: str, category: str = "healthy") -> dict:
    rpm = rng.uniform(18.0, 50.0)
    err = rng.uniform(0.0, 0.025)
    med = rng.uniform(85.0, 230.0)
    avg = med * rng.uniform(1.02, 1.20)
    p95 = med * rng.uniform(1.25, 1.80)
    s4 = rng.uniform(0.0, min(0.02, err))
    s5 = max(0.0, err - s4)
    return {
        "window_id": wid,
        "label": 0,
        "category": category,
        "request_frequency_rpm": round(rpm, 2),
        "error_rate": round(err, 5),
        "avg_latency_ms": round(avg, 2),
        "median_latency_ms": round(med, 2),
        "p95_latency_ms": round(p95, 2),
        "status_4xx_share": round(s4, 5),
        "status_5xx_share": round(s5, 5),
        "status_429_share": round(rng.uniform(0.0, min(0.01, s4)), 5),
        "status_401_share": round(rng.uniform(0.0, min(0.01, s4)), 5),
        "status_503_share": round(rng.uniform(0.0, min(0.01, s5)), 5),
        "volume_change_ratio": round(rng.uniform(0.72, 1.38), 4),
        "latency_spike_ratio": round(p95 / max(1.0, med), 4),
        "connection_failure_freq": round(rng.uniform(0.0, 0.012), 5),
        "pcap_reset_count": round(rng.uniform(0.0, 1.2), 2),
        "pcap_retransmit_count": round(rng.uniform(0.0, 2.2), 2),
        "pcap_packet_rate": round(rng.uniform(0.0, 26.0), 2),
    }


def generate_independent_dataset(seed: int = 91827364) -> pd.DataFrame:
    rng = random.Random(seed)
    rows: list[dict] = []
    idx = 0

    for _ in range(30):
        idx += 1
        rows.append(_base_healthy(rng, f"IND-{idx:04d}", "healthy"))

    for _ in range(30):
        idx += 1
        r = _base_healthy(rng, f"IND-{idx:04d}", "noisy_healthy")
        r["request_frequency_rpm"] = round(rng.uniform(15.0, 68.0), 2)
        r["volume_change_ratio"] = round(rng.uniform(0.65, 1.65), 4)
        r["error_rate"] = round(rng.uniform(0.01, 0.065), 5)
        r["status_4xx_share"] = round(r["error_rate"] * 0.6, 5)
        r["status_5xx_share"] = round(r["error_rate"] * 0.4, 5)
        r["p95_latency_ms"] = round(r["median_latency_ms"] * rng.uniform(1.5, 2.1), 2)
        r["latency_spike_ratio"] = round(r["p95_latency_ms"] / max(1.0, r["median_latency_ms"]), 4)
        rows.append(r)

    for _ in range(30):
        idx += 1
        r = _base_healthy(rng, f"IND-{idx:04d}", "rate_limit_burst")
        r["label"] = 1
        r["status_429_share"] = round(rng.uniform(0.25, 0.78), 5)
        r["status_4xx_share"] = r["status_429_share"]
        r["error_rate"] = r["status_429_share"]
        r["request_frequency_rpm"] = round(rng.uniform(75.0, 180.0), 2)
        r["volume_change_ratio"] = round(rng.uniform(2.0, 4.5), 4)
        rows.append(r)

    for _ in range(30):
        idx += 1
        r = _base_healthy(rng, f"IND-{idx:04d}", "server_errors")
        r["label"] = 1
        err = rng.uniform(0.30, 0.92)
        r["error_rate"] = round(err, 5)
        r["status_5xx_share"] = round(err, 5)
        r["status_503_share"] = round(err * rng.uniform(0.6, 1.0), 5)
        rows.append(r)

    for _ in range(30):
        idx += 1
        r = _base_healthy(rng, f"IND-{idx:04d}", "dns_failures")
        r["label"] = 1
        cf = rng.uniform(0.22, 0.75)
        r["connection_failure_freq"] = round(cf, 5)
        r["error_rate"] = round(cf, 5)
        r["pcap_retransmit_count"] = round(rng.uniform(4.0, 18.0), 2)
        rows.append(r)

    for _ in range(30):
        idx += 1
        r = _base_healthy(rng, f"IND-{idx:04d}", "high_latency")
        r["label"] = 1
        med = rng.uniform(280.0, 750.0)
        p95 = med * rng.uniform(3.0, 8.0)
        r["median_latency_ms"] = round(med, 2)
        r["avg_latency_ms"] = round(med * rng.uniform(1.6, 2.7), 2)
        r["p95_latency_ms"] = round(p95, 2)
        r["latency_spike_ratio"] = round(p95 / max(1.0, med), 4)
        rows.append(r)

    for _ in range(30):
        idx += 1
        r = _base_healthy(rng, f"IND-{idx:04d}", "mixed_incidents")
        r["label"] = 1
        err = rng.uniform(0.20, 0.55)
        r["error_rate"] = round(err, 5)
        r["status_429_share"] = round(err * 0.4, 5)
        r["status_503_share"] = round(err * 0.4, 5)
        r["status_4xx_share"] = round(err * 0.4, 5)
        r["status_5xx_share"] = round(err * 0.6, 5)
        r["connection_failure_freq"] = round(rng.uniform(0.10, 0.30), 5)
        r["p95_latency_ms"] = round(r["median_latency_ms"] * rng.uniform(2.8, 5.0), 2)
        r["latency_spike_ratio"] = round(r["p95_latency_ms"] / max(1.0, r["median_latency_ms"]), 4)
        rows.append(r)

    for _ in range(30):
        idx += 1
        r = _base_healthy(rng, f"IND-{idx:04d}", "subtle_anomalies")
        r["label"] = 1
        r["error_rate"] = round(rng.uniform(0.11, 0.19), 5)
        r["status_5xx_share"] = round(r["error_rate"], 5)
        r["p95_latency_ms"] = round(r["median_latency_ms"] * rng.uniform(2.1, 2.9), 2)
        r["latency_spike_ratio"] = round(r["p95_latency_ms"] / max(1.0, r["median_latency_ms"]), 4)
        rows.append(r)

    for _ in range(30):
        idx += 1
        r = _base_healthy(rng, f"IND-{idx:04d}", "unseen_auth_rst_storm")
        r["label"] = 1
        r["status_401_share"] = round(rng.uniform(0.30, 0.70), 5)
        r["status_4xx_share"] = r["status_401_share"]
        r["error_rate"] = round(min(1.0, r["status_401_share"] + rng.uniform(0.05, 0.20)), 5)
        r["pcap_reset_count"] = round(rng.uniform(15.0, 60.0), 2)
        r["pcap_packet_rate"] = round(rng.uniform(90.0, 240.0), 2)
        r["request_frequency_rpm"] = round(rng.uniform(85.0, 190.0), 2)
        r["volume_change_ratio"] = round(rng.uniform(2.2, 4.8), 4)
        rows.append(r)

    df = pd.DataFrame(rows)
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT_CSV, index=False)
    return df


def _eval_model(version: str, df: pd.DataFrame) -> dict:
    bundle = load_model_bundle(DEFAULT_MODEL_DIR, model_version=version)
    if bundle is None:
        raise FileNotFoundError(f"Model bundle {version} missing!")
    det = AnomalyDetector(bundle)
    X = validate_feature_frame(df[FEATURE_NAMES])
    y_true = df["label"].astype(int).to_numpy()
    scored = det.score_feature_frame(X)
    y_pred = np.array([1 if s["anomaly_flag"] else 0 for s in scored], dtype=int)
    m = _binary_metrics(y_true, y_pred)

    by_cat: dict[str, dict] = defaultdict(lambda: {"total": 0, "flagged": 0})
    for i, s in enumerate(scored):
        cat = str(df.iloc[i]["category"])
        by_cat[cat]["total"] += 1
        if s["anomaly_flag"]:
            by_cat[cat]["flagged"] += 1

    return {
        "model_version": version,
        "decision_threshold": det.decision_threshold,
        "pattern_gate": det.pattern_gate,
        "metrics": m,
        "confusion_matrix": {"labels": ["healthy", "anomaly"], "matrix": [[m["tn"], m["fp"]], [m["fn"], m["tp"]]]},
        "by_category": {
            c: {
                "total": d["total"],
                "flagged": d["flagged"],
                "rate_pct": round((d["flagged"] / max(1, d["total"])) * 100.0, 1),
            }
            for c, d in sorted(by_cat.items())
        },
    }


def main() -> None:
    df = generate_independent_dataset(seed=91827364)
    v11 = _eval_model("iforest-v1.1.0", df)
    v12 = _eval_model("iforest-v1.2.0", df)
    report = {
        "dataset": str(OUT_CSV.name),
        "seed": 91827364,
        "total_windows": int(len(df)),
        "healthy_windows": int(np.sum(df["label"] == 0)),
        "anomalous_windows": int(np.sum(df["label"] == 1)),
        "categories": sorted(df["category"].unique().tolist()),
        "models": {"iforest-v1.1.0": v11, "iforest-v1.2.0": v12},
    }
    OUT_JSON.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

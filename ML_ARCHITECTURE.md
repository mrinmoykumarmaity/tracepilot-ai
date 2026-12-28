# TracePilot — Machine Learning & Anomaly Detection Architecture

## 1. Strict Separation of Concerns

TracePilot maintains a **hard architectural boundary** between two independent engines:

1. **Deterministic Root Cause Classifier** (`shared/tracepilot_shared/classifier.py`)  
   Assigns one of the 8 canonical failure classes (`rate_limit`, `auth_rejected`, `upstream_503`, `request_timeout`, `dns_name_error`, `tcp_refused`, `tls_cert_error`, `db_pool_timeout`), `healthy`, or `inconclusive` using explicit threshold rules and exact evidence citations.
2. **ML Anomaly Detection Engine** (`shared/tracepilot_shared/ml/`)  
   Uses `StandardScaler` + `IsolationForest` trained **exclusively on healthy baseline windows** to flag statistical deviations (traffic spikes, error-rate surges, latency spikes, connection-failure bursts, unusual API usage patterns). **Anomaly scores never override, modify, or replace the deterministic root cause classification.**

> **Important:** Raw Isolation Forest anomaly scores are **signed decision-function values** (shifted/normalized distance to the isolation boundary — lower means more anomalous). They are **never presented as probabilities**.

---

## 2. Feature Engineering (`shared/tracepilot_shared/ml/features.py`)

Computed with **Pandas** and **NumPy** per minute window and summarized per incident window:

| # | Feature Name | Definition |
| --- | --- | --- |
| 1 | `request_frequency_rpm` | Total requests observed in the minute window |
| 2 | `error_rate` | `failures / max(1, attempts)` in `[0.0, 1.0]` |
| 3 | `avg_latency_ms` | Mean latency across attempts with latency (`0.0` if absent) |
| 4 | `median_latency_ms` | Median latency across attempts with latency (`0.0` if absent) |
| 5 | `p95_latency_ms` | 95th percentile latency across attempts (`0.0` if absent) |
| 6 | `status_4xx_share` | Share of attempts with HTTP 400–499 |
| 7 | `status_5xx_share` | Share of attempts with HTTP 500–599 |
| 8 | `status_429_share` | Share of attempts with HTTP 429 |
| 9 | `status_401_share` | Share of attempts with HTTP 401 |
| 10 | `status_503_share` | Share of attempts with HTTP 503 |
| 11 | `volume_change_ratio` | Current window requests / rolling median window requests (`1.0` when baseline flat) |
| 12 | `latency_spike_ratio` | `p95_latency_ms / max(1.0, median_latency_ms)` |
| 13 | `connection_failure_freq` | Share of attempts with `TIMEOUT`, `DNS_NXDOMAIN`, `ECONNREFUSED`, `CERT_VERIFY_FAILED`, or `POOL_TIMEOUT` |
| 14 | `pcap_reset_count` | TCP RST packet count matched to the window (when PCAP attached; `0.0` otherwise) |
| 15 | `pcap_retransmit_count` | TCP retransmission estimate (when PCAP attached; `0.0` otherwise) |
| 16 | `pcap_packet_rate` | Retained PCAP packet rate per minute (when PCAP attached; `0.0` otherwise) |

All values are coerced with finite-number guards (`np.nan_to_num`) to eliminate `NaN`/`inf` propagation.

---

## 3. Dataset Split & Leakage Prevention (`shared/tracepilot_shared/ml/datasets.py`)

Three strictly disjoint, seeded datasets are generated:

- **Training Baseline (`ml_data/baseline_train.csv`, seed `41001`):** 240 **healthy-only** minute windows covering typical diurnal traffic, latency, and occasional isolated 0–2% noise.
- **Calibration Set (`ml_data/calibration.csv`, seed `42002`):** 60 healthy + 60 synthetic anomalous windows used **only** to calibrate the anomaly decision threshold (maximizing F1).
- **Held-Out Evaluation Set (`ml_data/eval_anomaly.csv`, seed `43003`):** 100 healthy + 100 anomalous windows spanning all 5 anomaly patterns (`traffic_spike`, `error_rate_spike`, `latency_spike`, `connection_failure_spike`, `unusual_api_usage`). Never used for training or threshold tuning.

Automated tests assert zero overlapping `window_id` values across all three splits.

---

## 4. Training, Calibration & Versioning (`shared/tracepilot_shared/ml/trainer.py`)

- Pipeline: `StandardScaler` → `IsolationForest(n_estimators=150, max_samples="auto", contamination="auto", random_state=42)`
- Calibration: grid search over raw `decision_function` scores on `calibration.csv` to select `decision_threshold` maximizing F1 score while keeping false positive rate bounded.
- Versioning: artifacts stored under `ml_models/iso_forest_<version>.joblib` with companion metadata JSON (`iso_forest_<version>.meta.json`) recording `model_version`, `feature_names`, `thresholds`, `train_sha256`, `trained_at`, and calibration metrics; synced to MySQL/SQLite `ml_model_versions` table.
- Safe Fallback: if fewer than 8 healthy baseline rows exist or the model artifact is missing/corrupt, TracePilot returns **`"Baseline unavailable"`** cleanly with `available=False` and leaves classification unchanged.

---

## 5. Transparent Severity Rules (`shared/tracepilot_shared/ml/severity.py`)

Severity is evaluated **only** for windows flagged as anomalous relative to the calibrated threshold (`margin = threshold - score`, higher means farther from healthy baseline):

| Severity | Transparent Rule (first match from highest) |
| --- | --- |
| **Critical** | `error_rate >= 0.50` OR `connection_failure_freq >= 0.40` OR `margin >= 0.16` |
| **High** | `error_rate >= 0.25` OR `latency_spike_ratio >= 4.0` OR `volume_change_ratio >= 3.5` OR `margin >= 0.10` |
| **Medium** | `error_rate >= 0.10` OR `latency_spike_ratio >= 2.5` OR `volume_change_ratio >= 2.0` OR `margin >= 0.04` |
| **Low** | Flagged anomalous by Isolation Forest with signals below Medium thresholds |

Non-anomalous windows report `severity = null` (`"Normal"` in UI charts).

---

## 6. Detected Anomaly Patterns

- `traffic_spike`: `volume_change_ratio >= 2.0` (or `request_frequency_rpm >= 80` vs baseline median)
- `error_rate_spike`: `error_rate >= 0.10`
- `latency_spike`: `p95_latency_ms >= 1000` or `latency_spike_ratio >= 2.5`
- `connection_failure_spike`: `connection_failure_freq >= 0.08` or `pcap_reset_count >= 5`
- `unusual_api_usage`: `status_4xx_share >= 0.15` or `status_429_share >= 0.10` or `status_401_share >= 0.10`

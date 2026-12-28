# TracePilot — Model Evaluation Report

All metrics below are **actual measured outputs** from [run_eval.py](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/evaluation/run_eval.py). **Zero paid API evaluation batches were executed.** Root-cause classification and ML anomaly detection are evaluated **independently**.

---

## 1. Deterministic Root Cause Classification (100 Cases)

- **Mode:** `rules_only` (seed `20261228`, labels isolated in `evaluation/answers/manifest.json`)
- **Saved Outputs:** [results.json](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/evaluation/results.json), [results.csv](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/evaluation/results.csv)

| Metric | Target | Measured Result |
| --- | --- | --- |
| Overall Accuracy (10 classes) | ≥ 85% | **100.0%** (`100 / 100`) |
| Failure Classification Accuracy (8 classes) | ≥ 85% | **100.0%** (`80 / 80`) |
| Healthy Controls (false alarms) | 0 | **10 / 10** (`0` false alarms, FPR `0.0000`) |
| Inconclusive Abstentions | — | **10 / 10** (FNR `0.0000`) |
| Macro Precision / Recall / F1 | — | **1.0000 / 1.0000 / 1.0000** |
| Weighted Precision / Recall / F1 | — | **1.0000 / 1.0000 / 1.0000** |
| Citation Validity | 100% | **100.0%** (`280 / 280`) |
| AI Fallback Frequency | — | `0.0%` (rules-only benchmark; no paid API calls) |
| Latency avg / p50 / p95 / max | p95 < 30 s | **2.75 ms / 2.55 ms / 4.69 ms / 6.86 ms** |

---

## 2. Independent ML Anomaly Detection (Held-Out 200 Windows)

- **Dataset:** `ml_data/eval_anomaly.csv` (`100` healthy + `100` anomalous, seed `43003`, strictly disjoint from train `41001` and calibration `42002`)
- **Saved Outputs:** [anomaly_results.json](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/evaluation/anomaly_results.json), [anomaly_results.csv](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/evaluation/anomaly_results.csv)

### Model Iteration Comparison (`iforest-v1.0.0` → `iforest-v1.1.0`)

Threshold tuning was performed **strictly on `calibration.csv`** — never on held-out `eval_anomaly.csv`:

| Model Version | Estimators | Threshold Strategy | Calib FPR / F1 | Held-Out Accuracy | Precision | Recall | F1 | FPR | FNR |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `iforest-v1.0.0` | `150` | Unconstrained F1 (`-0.026004`) | — | `84.5%` | `0.7805` | `0.9600` | `0.8610` | `0.2700` | `0.0400` |
| **`iforest-v1.1.0` (active)** | `200` | F1 subject to `FPR <= 0.08` (`-0.036393`) | `0.0667` / `0.8468` | **`88.0%`** | **`0.8654`** | **`0.9000`** | **`0.8824`** | **`0.1400`** | **`0.1000`** |

### Held-Out Detection by Pattern (`iforest-v1.1.0`)

| Pattern | Total | Detected | Detection Rate | Severity Breakdown |
| --- | --- | --- | --- | --- |
| `error_rate_spike` | 20 | 20 | **100.0%** | Critical: 16, High: 4 |
| `unusual_api_usage` | 20 | 20 | **100.0%** | Critical: 11, High: 9 |
| `connection_failure_spike` | 20 | 18 | **90.0%** | Critical: 10, High: 7, Medium: 1, Normal: 2 |
| `latency_spike` | 20 | 16 | **80.0%** | High: 13, Medium: 3, Normal: 4 |
| `traffic_spike` | 20 | 16 | **80.0%** | High: 10, Medium: 6, Normal: 4 |
| `healthy` (false alarms) | 100 | 14 | `14.0%` FPR | Normal: 86, Low: 13, Medium: 1 |

- **Inference Speed (200 windows):** `129.15 ms` total (**`0.646 ms / window`**)
- **Important Caveat:** Because training, calibration, and evaluation datasets are synthetic distributions, real production traffic will require collecting service-specific healthy baseline windows before relying on the 14% FPR benchmark. Raw signed Isolation Forest scores are never interpreted as probabilities.

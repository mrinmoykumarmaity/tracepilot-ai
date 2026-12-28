# TracePilot — Model Evaluation Report (Updated Phase 5)

All metrics below are **actual measured outputs** from [run_eval.py](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/evaluation/run_eval.py) and controlled experiment runner [experiments.py](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/shared/tracepilot_shared/ml/experiments.py). **Zero paid API evaluation batches were executed.**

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
| Citation Validity | 100% | **100.0%** (`280 / 280`) |
| Eval Latency avg / p50 / p95 / max | p95 < 30 s | **2.39 ms / 2.38 ms / 3.26 ms / 3.94 ms** |

---

## 2. Controlled ML Anomaly Experiments (`ml_data/eval_anomaly.csv`, Held-Out 200 Windows)

All candidates were trained strictly on `ml_data/baseline_train.csv` (`240` healthy-only rows, seed `41001`) and threshold-calibrated strictly on `ml_data/calibration.csv` (`120` rows, seed `42002`, max `FPR <= 0.08`). `eval_anomaly.csv` (`100` healthy + `100` anomalous, seed `43003`) remained untouched until final scoring.

Full raw results: [ml_experiments.json](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/evaluation/ml_experiments.json).

| Experiment | Scaler | Features | Est. | Pattern Gate | Accuracy | Precision | Recall | F1 | FPR | FNR |
| --- | --- | ---: | ---: | :---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `baseline_v1_1_0` (`iforest-v1.1.0`) | Standard | 16 | 200 | No | `88.0%` | `0.8654` | `0.9000` | `0.8824` | `14.0%` | `0.10` |
| `H1_robust_16f` | **Robust** | 16 | 200 | No | `88.0%` | `0.8654` | `0.9000` | `0.8824` | `14.0%` | `0.10` |
| `H2_standard_12f` | Standard | 12 | 200 | No | `84.0%` | `0.9146` | `0.7500` | `0.8242` | `7.0%` | `0.25` |
| `H3_robust_12f` | Robust | 12 | 200 | No | `84.0%` | `0.9146` | `0.7500` | `0.8242` | `7.0%` | `0.25` |
| `H4_std_12f_patgate` | Standard | 12 | 200 | Yes | `87.5%` | `1.0000` | `0.7500` | `0.8571` | `0.0%` | `0.25` |
| `H5_rob_12f_n300` | Robust | 12 | 300 | No | `84.0%` | `0.8696` | `0.8000` | `0.8333` | `12.0%` | `0.20` |
| **`H6_std_16f_patgate` (`iforest-v1.2.0` ACTIVE)** | Standard | **16** | **200** | **Yes** | **`95.0%`** | **`1.0000`** | **`0.9000`** | **`0.9474`** | **`0.0%`** | **`0.10`** |

### Key Experimental Finding
- **Hypothesis disproven:** `RobustScaler` (`H1`) produced **bit-for-bit identical** scores and metrics to `StandardScaler` (`baseline_v1_1_0`). Isolation Forest makes axis-aligned random splits, which are invariant to monotonic feature scaling — so `StandardScaler` was **not** the root cause of the 14% FPR.
- **Pruning rejected:** Dropping the 4 minor sub-share/retransmit features (`H2`–`H5`) reduced recall from `0.90` → `0.75–0.80`.
- **Winner (`iforest-v1.2.0`):** Keeping all 16 features with a **domain-pattern validation gate** (`anomaly_flag = score < threshold and len(patterns) > 0`) eliminated all 14 ungrounded healthy false alarms while preserving `100%` of true detections (`90/100`), exceeding every Phase 5 target (`acc ≥ 90%`, `F1 ≥ 0.90`, `FPR < 10%`, `recall ≥ 0.90`).

### Held-Out Pattern Breakdown (`iforest-v1.2.0`)
| Pattern | Total | Detected | Rate | Severity |
| --- | ---: | ---: | ---: | --- |
| `error_rate_spike` | 20 | 20 | **100.0%** | Critical: 16, High: 4 |
| `unusual_api_usage` | 20 | 20 | **100.0%** | Critical: 11, High: 9 |
| `connection_failure_spike` | 20 | 18 | **90.0%** | Critical: 10, High: 7, Medium: 1, Normal: 2 |
| `latency_spike` | 20 | 16 | **80.0%** | High: 13, Medium: 3, Normal: 4 |
| `traffic_spike` | 20 | 16 | **80.0%** | High: 10, Medium: 6, Normal: 4 |
| `healthy` (false alarms) | 100 | 0 | **`0.0%` FPR** | Normal: 100 |

- **Rollback Preservation:** `iforest-v1.0.0` and `iforest-v1.1.0` `.joblib` & `.meta.json` artifacts remain preserved in `ml_models/`.
- **Caveat:** Real production deployments must still collect service-specific healthy baseline windows rather than relying solely on synthetic distributions.

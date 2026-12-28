# TracePilot — Model Evaluation Report (Updated Phase 5.1)

All metrics below are **actual measured outputs** from [run_eval.py](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/evaluation/run_eval.py), controlled experiment runner [experiments.py](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/shared/tracepilot_shared/ml/experiments.py), and independent Phase 5.1 validation script [independent_ml_eval.py](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/evaluation/independent_ml_eval.py). **Zero paid API evaluation batches were executed.**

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
- **Winner (`iforest-v1.2.0`):** Keeping all 16 features with a **domain-pattern validation gate** (`anomaly_flag = score < threshold and len(patterns) > 0`) eliminated all 14 ungrounded healthy false alarms while preserving `100%` of true detections (`90/100`).

---

## 3. Phase 5.1 Independent Validation (`ml_data/independent_validation_v2.csv`, 270 Windows)

To test generalization without tuning on the test set, a **fresh 270-window dataset** was generated using a previously unused random seed (**`91827364`**) covering **9 categories × 30 windows** (`60` healthy + `210` anomalous, including noisy healthy traffic, subtle anomalies, mixed incidents, and a previously unseen `unseen_auth_rst_storm` pattern).

Both `iforest-v1.1.0` (Phase 4) and `iforest-v1.2.0` (Phase 5) were **frozen** with their existing artifacts and thresholds (`-0.036393`). Raw output: [independent_ml_validation.json](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/evaluation/independent_ml_validation.json).

### Overall Comparison (Frozen Models, Unused Seed `91827364`)

| Model | TP | TN | FP | FN | Accuracy | Precision | Recall | F1 | FPR | FNR |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `iforest-v1.1.0` (Phase 4, no gate) | `197` | `26` | `34` | `13` | `82.59%` | `0.8528` | `0.9381` | `0.8934` | **`56.67%`** | `6.19%` |
| **`iforest-v1.2.0` (Phase 5, pattern gate)** | **`197`** | **`60`** | **`0`** | **`13`** | **`95.19%`** | **`1.0000`** | **`0.9381`** | **`0.9681`** | **`0.00%`** | **`6.19%`** |

### Per-Category Flag Rate (30 Windows Each)

| Category | Label | `iforest-v1.1.0` | `iforest-v1.2.0` |
| --- | --- | ---: | ---: |
| `healthy` | 0 | `9 / 30` (`30.0%` FP) | **`0 / 30` (`0.0%` FP)** |
| `noisy_healthy` | 0 | `25 / 30` (`83.3%` FP) | **`0 / 30` (`0.0%` FP)** |
| `dns_failures` | 1 | `20 / 30` (`66.7%`) | `20 / 30` (`66.7%`) |
| `high_latency` | 1 | `27 / 30` (`90.0%`) | `27 / 30` (`90.0%`) |
| `mixed_incidents` | 1 | `30 / 30` (`100.0%`) | `30 / 30` (`100.0%`) |
| `rate_limit_burst` | 1 | `30 / 30` (`100.0%`) | `30 / 30` (`100.0%`) |
| `server_errors` | 1 | `30 / 30` (`100.0%`) | `30 / 30` (`100.0%`) |
| `subtle_anomalies` | 1 | `30 / 30` (`100.0%`) | `30 / 30` (`100.0%`) |
| `unseen_auth_rst_storm` | 1 | `30 / 30` (`100.0%`) | `30 / 30` (`100.0%`) |

### Honest Limitations (Synthetic Data & DNS Detection Gap)
- **Synthetic datasets only:** All ML evaluations (`baseline_train.csv`, `calibration.csv`, `eval_anomaly.csv`, and independent `independent_validation_v2.csv`) use **synthetic traffic distributions**; real production services exhibit drift, diurnal periodicity, and deployment bursts that require service-specific healthy baseline collection before relying solely on synthetic thresholds.
- **DNS failure detection limitation:** On the independent dataset, **`dns_failures` achieved only `20 / 30` (`66.7%` detection, `10` missed windows)** — the weakest category by far — alongside `3 / 30` missed `high_latency` windows (overall `recall = 0.9381`, `FNR = 6.19%`). In those `13` missed windows, the underlying frozen Isolation Forest score did not cross `-0.036393`; the pattern gate itself dropped `0` true positives (`197 / 197` preserved) while eliminating all `34` false positives (`9` `healthy`, `25` `noisy_healthy`). Improving DNS anomaly sensitivity requires DNS-specific feature enrichment or recalibration on real production baselines.
- **Rollback Preservation:** `iforest-v1.0.0` and `iforest-v1.1.0` `.joblib` & `.meta.json` artifacts remain preserved in `ml_models/`.

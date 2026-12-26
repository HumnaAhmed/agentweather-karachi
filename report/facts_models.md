# Facts for report sections 5, 6 and 7 (models)

Collected 26 December 2026. Facts only. Numbers are copied, not re-computed, except where it says so.

Sources used:

- **REG**: `model_card.json` downloaded from the newest version of each model in the Hopsworks Model Registry, read on 26 December 2026. The registry's separate `training_metrics` field was not read.
- **RUN**: log of GitHub `Daily training` run 51425593919 (23 December 2026, 20:01 UTC), the newest successful run.
- Files under `docs/` are named beside their numbers.

## Section 5: EDA

All from `docs/eda_findings.md`. Data: 17,610 hourly rows, 10 December 2024 00:00 to 13 December 2026 17:00 UTC, none missing or imputed for the eight targets; 732 complete local days. Source is model output, not station measurements.

| Target | Level and spread | Pattern | 24 h autocorrelation |
|---|---|---|---:|
| `aqi` | mean 89.05, median 83, range 41 to 177, skew 1.213; 23.15% of hours above 100 | monthly mean 108.8 (January) to 75.94 (September) | 0.7247 |
| `temperature_c` | mean 26.57 C, median 27.5, range 9.3 to 41.2 | daily 23.53 C (06:00) to 30.4 C (14:00); monthly 19.23 to 30.45 C | 0.97 |
| `precip_mm` | 1,255 wet hours (7.13%); wet median 0.1 mm, maximum 16.5; skew 29.09 | highest in August, lowest in February | 0.06305 |
| `precip_prob` | 14.76% of hours above zero; mean 2.672%; skew 5.801 | 20.44% in wet hours, 1.309% in dry hours | 0.4964 (`docs/eda/results.json`) |
| `humidity_pct` | mean 64.25%, median 69, range 5 to 100 | daily 47.01% (13:00) to 76.86% (06:00) | 0.8432 |
| `uv_index` | 51.81% of hours zero | hourly mean peaks 6.881 at 12:00 | 0.9788 |
| `wind_speed` | mean 3.005 m/s, median 2.93, maximum 7.44 | daily 2.639 (06:00) to 3.749 (15:00) m/s | 0.6894 |
| `wind_dir` | circular mean 267.7 degrees, resultant length 0.5194; WSW 26.02% | westerly most of the year, north-easterly in winter | sin 0.7087, cos 0.7551 |

- Relations: AQI against PM2.5 0.7133 hourly and 0.9613 against the trailing 24-hour PM2.5 mean; temperature against `wind_dir_cos` -0.6376; humidity against `wind_dir_sin` -0.48; AQI against wind speed -0.379.
- Modelling decisions named there: two-step model for zero-inflated rain; hour-of-day terms and 24-hour lags; month terms; sine and cosine for wind direction; PM2.5 history as input.
- Figures: `docs/eda/`.
- Baseline figures in `docs/eda_findings.md`: value-now definition (value at time t for t+24h), recomputed on 26 December 2026 over 3,485 rows from 17 July to 9 December 2026. MAE over hourly standard deviation: uv_index 0.09, temperature_c 0.21, precip_mm 0.30, precip_prob 0.32, humidity_pct 0.33, aqi 0.46, wind_speed 0.54.
- **Caveat:** the old definition (value 48 hours before the forecast time) remains in `scripts/run_eda.py`, `docs/eda/results.json` and the `baseline_vs_variability` figure, so that figure must not be used in the report.

## Section 6: models and evaluation (static study)

- Naive baseline: the value at time t, used as the forecast for t+24h (`docs/baseline.md`). The first version used the value at t-24h, which is 48 hours before the forecast time, and was replaced.
- Split: chronological 70/15/15 of rows with known targets, the last 24 hours of train and of validation dropped (`docs/baseline.md`, `src/agentweather/splits.py`). Snapshot 17,624 rows, newest 2026-12-14 07:00 UTC (`docs/model_results.md`).

| Split | First (UTC) | Last (UTC) | Rows |
|---|---|---|---:|
| train | 2024-12-10 00:00 | 2026-05-06 07:00 | 12,296 |
| validation | 2026-05-07 08:00 | 2026-08-24 07:00 | 2,616 |
| test | 2026-08-25 08:00 | 2026-12-13 07:00 | 2,640 |

- All settings chosen on validation. Model picked per target by validation RMSE on the SARIMAX origins (00, 06, 12, 18 UTC); test columns took no part (`docs/model_results.md`).

Test set, SARIMAX origins (432 rows), from `docs/model_results.md` (tables 'Test, SARIMAX origins' and 'Best model per target'):

| Target | Picked | RMSE | MAE | R2 | Baseline RMSE | Baseline MAE | Baseline R2 | Beats baseline on RMSE / MAE / R2 |
|---|---|---:|---:|---:|---:|---:|---:|---|
| `aqi` | LSTM | 13.3110 | 10.0348 | 0.6049 | 16.2720 | 11.2685 | 0.4096 | yes / yes / yes |
| `temperature_c` | Random Forest | 1.0969 | 0.7873 | 0.9093 | 1.1091 | 0.7958 | 0.9072 | yes / yes / yes |
| `precip_mm` | Random Forest | 0.0378 | 0.0160 | -0.1486 | 0.0391 | 0.0088 | -0.2307 | yes / no / yes |
| `precip_prob` | LSTM | 6.7828 | 2.5839 | -0.2658 | 5.7627 | 1.6157 | 0.0863 | no / no / no |
| `humidity_pct` | Random Forest | 11.2122 | 7.8499 | 0.7578 | 12.4422 | 8.1134 | 0.7017 | yes / yes / yes |
| `uv_index` | Random Forest | 0.3494 | 0.1269 | 0.9795 | 0.3495 | 0.1262 | 0.9795 | yes / no / yes |
| `wind_speed` | Random Forest | 0.8012 | 0.6169 | 0.5137 | 0.9021 | 0.6909 | 0.3835 | yes / yes / yes |
| `wind_dir` | Random Forest | 43.8616 | 27.4652 | 0.5642 | 44.8808 | 27.9606 | 0.5437 | yes / yes / yes |

- No model beats the baseline on all three metrics for `precip_prob` on any of the four row sets; also `temperature_c` (validation, SARIMAX origins) and `uv_index` (test, SARIMAX origins) (`docs/model_results.md`).

### Scalers are fitted on the training part only (checked in the code)

| Model | What is fitted | Where |
|---|---|---|
| LSTM | input and target mean and standard deviation from `train` only; the same values are applied to other rows | `src/agentweather/lstm.py` lines 122-129 (fit), 85 (apply) |
| Ridge | `StandardScaler` inside a pipeline, fitted on rows of `train` only | `src/agentweather/models_ml.py` lines 74, 94-95, 106 |
| Random Forest, rain two-part model, SARIMAX | no scaler found in their modules | `src/agentweather/models_ml.py`, `hurdle.py`, `sarimax.py` (text search) |

- Callers pass the training split: `scripts/train_ml.py` line 152, `scripts/train_lstm.py` line 46, `src/agentweather/training.py` (`_fit`).
- The static LSTM uses validation for early stopping (not for scaling). The daily LSTM has no validation data in fitting (fixed epochs).

## Section 7: daily training and Model Registry

### Rules

- Champion: lowest validation RMSE among candidates whose RMSE is below the baseline's, else the baseline (`docs/training.md`).
- Replacement: new RMSE below 98% of the registered model's RMSE on the same rows (`REPLACEMENT_MARGIN = 0.02`, `src/agentweather/model_config.py` line 13; `registry.py` line 189). The code uses strictly lower than; the docs say 'at least 2 percent lower'.
- First registration needs no margin. A registered model that cannot be scored is replaced (`docs/training.md`).
- Window: last 30 days of rows with a target; training ends 24 hours before it (`model_config.py` line 9, `training.py` line 81).
- Sparse rule (`precip_mm`, `precip_prob`): stretched back up to 180 days until it has 50 wet hours (`precip_mm` above 0); if 180 days are not enough, the registered model is kept (`model_config.py` lines 17-19, `training.py` line 98, `registry.py` line 183). 50 is marked proposed.
- Schedule 02:23 and 14:23 UTC; run stops if the newest feature row is over 6 hours old (`docs/training.md`).

### Champions now

Versions: `aqi` v2, `temperature_c` v2, `precip_mm` v1, `precip_prob` v1, `humidity_pct` v2, `uv_index` v1, `wind_speed` v2, `wind_dir` v4 (REG).

Dates are the times of the input rows (UTC); each target value is 24 hours later. 'Scored' is how many validation rows the stored metrics use.

#### `aqi`: lstm, version 2

| Model | RMSE | MAE | R2 | Source |
|---|---:|---:|---:|---|
| champion | 17.0785 | 13.8285 | 0.5856 | REG |
| baseline, same rows | 25.5667 | 18.9903 | 0.0713 | REG |

- Validation 2026-11-22 07:00 to 2026-12-22 06:00; rows 720, scored 720, wet 10 (REG).
- Training 2024-12-10 00:00 to 2026-11-21 06:00; 17,071 rows. Data snapshot 2026-12-23 06:00 (REG).

#### `temperature_c`: lstm, version 2

| Model | RMSE | MAE | R2 | Source |
|---|---:|---:|---:|---|
| champion | 1.4198 | 1.0821 | 0.8459 | REG |
| baseline, same rows | 1.5066 | 1.1257 | 0.8265 | REG |

- Validation 2026-11-22 18:00 to 2026-12-22 17:00; rows 720, scored 720, wet 10 (REG).
- Training 2024-12-10 00:00 to 2026-11-21 17:00; 17,082 rows. Data snapshot 2026-12-23 17:00 (REG).

#### `precip_mm`: hurdle_rf, version 1

| Model | RMSE | MAE | R2 | Source |
|---|---:|---:|---:|---|
| champion | 0.0129 | 0.0017 | -0.0169 | REG |
| baseline, same rows | 0.0183 | 0.0033 | -1.0339 | REG |

- Validation 2026-11-19 02:00 to 2026-12-19 01:00; rows 720, scored 120, wet 9 in the 30-day window of that date (`docs/model_registry.md`; not stored in the card) (REG).
- Training 2024-12-10 00:00 to 2026-11-18 01:00; 16,994 rows. Data snapshot 2026-12-20 01:00 (REG).
- Registered under the earlier scoring rule: metrics use only part of the window's rows.

#### `precip_prob`: lstm, version 1

| Model | RMSE | MAE | R2 | Source |
|---|---:|---:|---:|---|
| champion | 2.5169 | 1.1080 | -0.1893 | REG |
| baseline, same rows | 3.2352 | 0.7667 | -0.9651 | REG |

- Validation 2026-11-19 02:00 to 2026-12-19 01:00; rows 720, scored 120, wet 9 in the 30-day window of that date (`docs/model_registry.md`; not stored in the card) (REG).
- Training 2024-12-10 00:00 to 2026-11-18 01:00; 16,994 rows. Data snapshot 2026-12-20 01:00 (REG).
- Registered under the earlier scoring rule: metrics use only part of the window's rows.

#### `humidity_pct`: lstm, version 2

| Model | RMSE | MAE | R2 | Source |
|---|---:|---:|---:|---|
| champion | 15.3584 | 12.1775 | 0.5423 | REG |
| baseline, same rows | 19.3242 | 13.3125 | 0.2754 | REG |

- Validation 2026-11-21 10:00 to 2026-12-21 09:00; rows 720, scored 720, wet 10 (REG).
- Training 2024-12-10 00:00 to 2026-11-20 09:00; 17,050 rows. Data snapshot 2026-12-22 09:00 (REG).

#### `uv_index`: random_forest, version 1

| Model | RMSE | MAE | R2 | Source |
|---|---:|---:|---:|---|
| champion | 0.1862 | 0.0719 | 0.9898 | REG |
| baseline, same rows | 0.1938 | 0.0721 | 0.9889 | REG |

- Validation 2026-11-19 02:00 to 2026-12-19 01:00; rows 720, scored 120, wet 9 in the 30-day window of that date (`docs/model_registry.md`; not stored in the card) (REG).
- Training 2024-12-10 00:00 to 2026-11-18 01:00; 16,994 rows. Data snapshot 2026-12-20 01:00 (REG).
- Registered under the earlier scoring rule: metrics use only part of the window's rows.

#### `wind_speed`: lstm, version 2

| Model | RMSE | MAE | R2 | Source |
|---|---:|---:|---:|---|
| champion | 0.6902 | 0.5392 | 0.1911 | REG |
| baseline, same rows | 0.8745 | 0.6804 | -0.2986 | REG |

- Validation 2026-11-22 07:00 to 2026-12-22 06:00; rows 720, scored 720, wet 10 (REG).
- Training 2024-12-10 00:00 to 2026-11-21 06:00; 17,071 rows. Data snapshot 2026-12-23 06:00 (REG).

#### `wind_dir`: lstm, version 4

| Model | RMSE | MAE | R2 | Source |
|---|---:|---:|---:|---|
| champion | 54.4253 | 39.4168 | 0.5019 | REG |
| baseline, same rows | 65.0017 | 47.7236 | 0.2895 | REG |

- Validation 2026-11-22 18:00 to 2026-12-22 17:00; rows 720, scored 720, wet 10 (REG).
- Training 2024-12-10 00:00 to 2026-11-21 17:00; 17,082 rows. Data snapshot 2026-12-23 17:00 (REG).

### The same champions scored again on the newest successful run (RUN)

30-day window: 720 validation rows, 10 wet, training 17,082 rows. Rain window: 107 days, 2,568 validation rows, 55 wet, training 15,234 rows. Newest feature row 2026-12-23 17:00 UTC. The log gives no MAE or R2 for a kept registered model.

| Target | Registered before the run | Its RMSE | Its MAE, R2 | Baseline RMSE | Baseline MAE | Baseline R2 | Result |
|---|---|---:|---|---:|---:|---:|---|
| `aqi` | v2 lstm | 17.2135 | TODO | 25.6416 | 19.1097 | 0.0687 | kept, now v2 |
| `temperature_c` | v1 random_forest | 1.4662 | TODO | 1.5066 | 1.1257 | 0.8265 | replaced, now v2 |
| `precip_mm` | v1 hurdle_rf | 0.0505 | TODO | 0.0692 | 0.0074 | -0.8627 | kept, now v1 |
| `precip_prob` | v1 lstm | 4.2593 | TODO | 5.8338 | 1.3657 | 0.0113 | kept, now v1 |
| `humidity_pct` | v2 lstm | 14.9294 | TODO | 19.0132 | 13.0069 | 0.2665 | kept, now v2 |
| `uv_index` | v1 random_forest | 0.1817 | TODO | 0.1959 | 0.0732 | 0.9856 | kept, now v1 |
| `wind_speed` | v2 lstm | 0.6909 | TODO | 0.8697 | 0.6767 | -0.2718 | kept, now v2 |
| `wind_dir` | v3 lstm | 55.7459 | TODO | 65.0017 | 47.7236 | 0.2895 | replaced, now v4 |

For the two replaced targets the new champions' RMSE, MAE and R2 are in the REG tables above.

### Caveats

- **Rain models scored partly on their own training rows:** in that run, the registered `precip_mm` and `precip_prob` models (v1) had been trained on 1,760 of the 2,568 rows they were scored on. This favours them (RUN, `docs/training.md`).
- So their stored v1 RMSE (0.0129 and 2.5169, 120 scored rows) and the newer one (0.0505 and 4.2593, 2,568 rows) are on different rows and cannot be compared with each other.
- The champion is picked and reported on the same rows, so its RMSE is likely optimistic. A kept model is not refitted (`docs/training.md`).
- `docs/model_registry.md` and the table in `report/report.md` section 7 are from 20 December and are out of date.

### Runs since 23 December

- `Daily training`: all five scheduled runs from 24 December 08:59 to 26 December 08:47 UTC failed on the stale-data guard, newest row 2026-12-23 20:00 UTC (GitHub logs). Nothing was trained or registered in them.
- `Hourly ingestion`: the last three runs listed (26 December 02:39, 06:03, 09:06 UTC) failed. The one log read (run 51925854842) ends with `Upsert of karachi_observations` failing three times with `JobExecutionException`. Cause behind that exception, and of the other two failures: TODO.

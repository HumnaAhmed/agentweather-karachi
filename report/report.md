# AgentWeather Karachi: internship report

Weather data by [Open-Meteo.com](https://open-meteo.com/) (CC BY 4.0).

Skeleton only. Under each heading, write your own text and delete the three lists as you go.
Numbers are copied from the files named beside them, as they stood on 24 December 2026; re-check them before submitting.

## 1 Overview

### What this section must cover
- [ ] The problem: hourly weather and air-quality forecasts for Karachi, 24 hours ahead
- [ ] The eight targets
- [ ] The system from source to dashboard, in your own words (a diagram helps)
- [ ] Where the mentor brief's points are answered (sources, imputation, model choices, issues and fixes, agent performance, drift, LLM call failures)

### Source docs
- `README.md`
- `docs/units.md`
- `docs/agents.md`
- `docs/deployment.md`

### Numbers to quote
- [ ] Data window verified back to 10 December 2024, two years (`README.md`)
- [ ] 8 targets; 24 hours ahead (`docs/agents.md`)
- [ ] Units of every target, wind speed in m/s (`docs/units.md`)

## 2 Data sources

### What this section must cover
- [ ] Open-Meteo as the only source, with attribution and licence
- [ ] Why OpenWeather and AQICN were replaced
- [ ] Which variable and endpoint gives each target, live and history
- [ ] The US AQI scale
- [ ] Limits: model output not station data, request limits, the unverified history entitlement, precipitation probability provenance

### Source docs
- `docs/source_audit.md`
- `docs/backfill_report.md`
- `docs/precip_prob_check.md`
- `docs/units.md`
- `docs/pipeline_log.md` (Step B, Source pivot)

### Numbers to quote
- [ ] Free limits 600/minute, 5,000/hour, 10,000/day, 300,000/month (`docs/source_audit.md`)
- [ ] Air-quality global models about 45 km and 11 km resolution, three-hourly underlying (`docs/source_audit.md`)
- [ ] US AQI range 0-500 (`docs/source_audit.md`)
- [ ] Two-year attempt: 17,544 hourly rows, 0.00% missing (`docs/backfill_report.md`)
- [ ] `precip_prob`: 85.23% zeros, mean 2.6806; mean 20.4621 in wet hours against 1.3129 in dry hours (`docs/precip_prob_check.md`)

## 3 Pipeline (ingestion, backfill, alignment, imputation, features, targets)

### What this section must cover
- [ ] Ingestion: what each run fetches, writes and refuses to write
- [ ] Backfill: feasibility check and the two-year load
- [ ] Alignment: UTC hours, duplicates, gaps
- [ ] Imputation: the rule per column and why (your reasons)
- [ ] Features: time, differences, rolling, lags, and no use of future values
- [ ] Targets: 24-hour shift and forecast rows
- [ ] The gap that had to be filled

### Source docs
- `docs/ingestion.md`
- `docs/backfill_report.md`
- `docs/imputation.md`
- `docs/data_quality.md`
- `docs/features.md`
- `docs/pipeline_log.md` (Step 3, Step 4, Data gap fill)

### Numbers to quote
- [ ] Each run: 3 past days fetched, latest 48 hours upserted, 24 of them forecast rows (`docs/ingestion.md`)
- [ ] 17,544 rows before and after imputation; 0 imputed values; 0 rows with missing values; 2024-12-10 00:00 to 2026-12-10 23:00 UTC (`docs/data_quality.md`)
- [ ] Gap limits: 1-3 hours for weather columns, 1-6 hours for `aqi` and particles (`docs/imputation.md`)
- [ ] Rolling windows 3, 6, 24 hours; lag 24 hours (`docs/features.md`)
- [ ] 17 missing hours and 24 empty targets before the fix; 17,610 rows and no gaps after (`docs/data_quality.md`)
- [ ] Scheduled ingestion at minutes 17 and 47 (`README.md`)
- [ ] TODO: how many ingestion batches have ever needed imputation

## 4 Feature Store

### What this section must cover
- [ ] Why a Feature Store, and what is in each group
- [ ] Keys and upserts, and why there is a version 2
- [ ] The log groups and the explanations table
- [ ] Free-tier limits and test rows that cannot be deleted

### Source docs
- `docs/feature_store.md`
- `docs/explainability.md` (The table)
- `docs/pipeline_log.md` (Step 3, Upsert failure, Upsert retry)

### Numbers to quote
- [ ] 2 feature groups (version 2) and 6 log groups (`docs/feature_store.md`)
- [ ] `explanations` version 1: 609 rows on 22 December (`docs/explainability.md`)
- [ ] Re-upsert test: 0 inserted, 24 updated (`docs/pipeline_log.md`)
- [ ] TODO: current row count of each group (latest found: 17,762 rows on 20 December, `docs/pipeline_log.md`)

## 5 EDA

### What this section must cover
- [ ] What each target looks like: level, daily and seasonal pattern, skew, outliers
- [ ] Relations between variables
- [ ] Modelling decisions that came from the EDA
- [ ] Two or three figures you can explain

### Source docs
- `docs/eda_findings.md`
- `docs/eda/results.json` and the figures in `docs/eda/`

### Numbers to quote
- [ ] 17,610 rows, 732 complete local days (`docs/eda_findings.md`)
- [ ] AQI mean 89.05, median 83, range 41 to 177; 23.15% of hours above 100 (`docs/eda_findings.md`)
- [ ] Temperature mean 26.57 C, range 9.3 to 41.2 (`docs/eda_findings.md`)
- [ ] Rain: 1,255 wet hours (7.13%), skew 29.09 (`docs/eda_findings.md`)
- [ ] AQI against trailing 24-hour PM2.5: correlation 0.9613 (`docs/eda_findings.md`)
- [ ] 24-hour autocorrelation: UV 0.9788, temperature 0.97 (`docs/eda_findings.md`)

## 6 Models and evaluation

### What this section must cover
- [ ] The naive baseline and why it was redefined
- [ ] Chronological split and how settings were chosen
- [ ] Model choices: SARIMAX, Ridge, Random Forest, LSTM, two-part rain model, and why each
- [ ] RMSE, MAE, R2 in your own words; circular errors for wind direction
- [ ] Where models do not beat the baseline, said plainly

### Source docs
- `docs/baseline.md`
- `docs/model_results.md`
- `docs/model_results_ml.md`
- `docs/model_results_sarimax.md`
- `docs/model_results_lstm.md`
- `docs/model_results_hurdle.md`
- `docs/model_config.md`
- `docs/lstm_loss.png`

### Numbers to quote
- [ ] Split: train 12,296, validation 2,616, test 2,640 rows (`docs/model_results.md`)
- [ ] Test RMSE, baseline to best pick (`docs/model_results.md`, "Best model per target", SARIMAX origins; baseline from "Test, SARIMAX origins"):

| Target | Picked model | Baseline | Picked |
|---|---|---:|---:|
| `aqi` | LSTM | 16.2720 | 13.3110 |
| `temperature_c` | Random Forest | 1.1091 | 1.0969 |
| `precip_mm` | Random Forest | 0.0391 | 0.0378 |
| `precip_prob` | LSTM | 5.7627 | 6.7828 (worse) |
| `humidity_pct` | Random Forest | 12.4422 | 11.2122 |
| `uv_index` | Random Forest | 0.3495 | 0.3494 |
| `wind_speed` | Random Forest | 0.9021 | 0.8012 |
| `wind_dir` | Random Forest | 44.8808 | 43.8616 |

- [ ] No model beats the baseline on all three metrics for `precip_prob` on any of the four row sets (`docs/model_results.md`)
- [ ] LSTM: 64 units, 48 hours of input, 10 epochs run, epoch 5 kept (`docs/model_results_lstm.md`)
- [ ] Two-part rain model on test, all rows: RMSE 0.0560, MAE 0.0084; forecasts rain in only 28 hours; "always 0" MAE 0.0092 (`docs/model_results_hurdle.md`)
- [ ] 96 inputs for the classical models (`docs/model_results_ml.md`)

## 7 Training and Model Registry

### What this section must cover
- [ ] What the daily run does, step by step
- [ ] Champion rule, replacement margin, sparse rain rule, freshness guard
- [ ] The registered champions, and why they differ from section 6
- [ ] Known limitations of this way of choosing

### Source docs
- `docs/training.md`
- `docs/model_registry.md`
- `docs/model_config.md`
- `docs/pipeline_log.md` (First registry run, Decision rules tightened)

### Numbers to quote
- [ ] Runs at 02:23 and 14:23 UTC (`docs/training.md`)
- [ ] 30-day validation window, stretched up to 180 days for 50 wet hours (proposed) (`docs/training.md`)
- [ ] Replacement needs RMSE at least 2% lower; stale limit 6 hours (`docs/training.md`)
- [ ] Champions (`docs/model_registry.md`, window 2026-11-19 to 2026-12-19; `wind_dir` is version 2, the rest version 1):

| Target | Family | RMSE | Baseline RMSE |
|---|---|---:|---:|
| `aqi` | lstm | 16.4893 | 24.7945 |
| `temperature_c` | random_forest | 1.2951 | 1.3417 |
| `precip_mm` | hurdle_rf | 0.0129 | 0.0183 |
| `precip_prob` | lstm | 2.5169 | 3.2352 |
| `humidity_pct` | lstm | 15.1058 | 17.5390 |
| `uv_index` | random_forest | 0.1862 | 0.1938 |
| `wind_speed` | lstm | 0.7761 | 0.9991 |
| `wind_dir` | lstm | 56.6971 | 63.4616 |

- [ ] Rain window used: 104 days, 2,496 rows, 54 wet hours (`docs/model_registry.md`)
- [ ] TODO: whether the registry has changed since 20 December (runs on GitHub do not commit `docs/model_registry.md`)

## 8 Agents and agent performance

### What this section must cover
- [ ] The four agents, what each reads and writes, what happens when one fails
- [ ] LLM choice, fallback order and the report sanity check (and what it cannot catch)
- [ ] LLM call failures: what failed, why, what the system did
- [ ] Agent performance: calls, latency, fallback share
- [ ] Alert quality: hit, miss, not checkable, and why the sample is too small to judge

### Source docs
- `docs/agents.md`
- `docs/agent_performance.md`
- `docs/llm_fallback.md`
- `scripts/agent_performance.py`

### Numbers to quote
Snapshot exported 2026-12-24T01:29:52 UTC (`docs/agent_performance.md`). Consider re-running it before you submit.
- [ ] 16 attempts, 12 delivered calls (10 success, 2 template), 4 failed attempts (`docs/agent_performance.md`)
- [ ] All 4 failed attempts: HTTPError, 22 December 08:40 (`docs/agent_performance.md`); cause HTTP 401 from an old key (`docs/agents.md`)
- [ ] `openai/gpt-oss-120b` latency: median 0.51 s, p95 0.66 s, n=10 (`docs/agent_performance.md`)
- [ ] Answered at level 0: 83.3%; template: 16.7% (`docs/agent_performance.md`)
- [ ] 8 alerts: 6 AQI (info), 2 temperature (warning); LLM wording 7 of 8 (`docs/agent_performance.md`)
- [ ] Alert quality: 5 hit, 0 miss, 3 not checkable; only 5 checked, at least 10 wanted, so no conclusion (`docs/agent_performance.md`)
- [ ] Weather report: model answer accepted 5 of 6; 0 rejected by the check (`docs/agent_performance.md`)
- [ ] 8 x 24 = 192 forecast rows per run (`docs/agents.md`)
- [ ] Local run 812 s, of which 6 writes of 106 to 124 s (`docs/agents.md`)
- [ ] Groq limits read on 20 December: 10 requests/minute, 100/day, 8,000 tokens/minute, 200,000/day; tier not confirmed (`docs/llm_fallback.md`)
- [ ] TODO: LLM failures after 23 December 18:53 UTC
- [ ] TODO: how many scheduled agent runs have succeeded on GitHub

## 9 Drift detection (with my own justification)

### What this section must cover
- [ ] Data drift (PSI, KS) against model drift (error ratio), in your own words
- [ ] Windows compared and how often
- [ ] MY OWN justification for the chosen thresholds (not copied from any doc)
- [ ] Why the usual PSI cutoffs do not fit this data
- [ ] Why rain error ratios only log, and why drift-triggered training is off
- [ ] What has been observed so far, and what cannot be claimed without labelled drift

### Source docs
- `docs/drift_thresholds.md`
- `docs/drift_thresholds_agent_windows.md`
- `docs/agents.md` (Drift and the training switch)
- `docs/agent_performance.md` (Drift)
- `src/agentweather/agents/drift_config.py`

### Numbers to quote
- [ ] Usual cutoff PSI 0.25 is exceeded in 65.5% of checks; all 103 weeks have at least one variable above it (`docs/drift_thresholds.md`)
- [ ] Windows: last 168 hours against the 168 before; 5,763 check times in the study (`docs/drift_thresholds_agent_windows.md`)
- [ ] Chosen: PSI and KS at each variable's own p99 (set C), error ratio at each target's own p95 (set B), set on 23 December (`docs/agents.md`)
- [ ] Set C alarm rate: PSI 9.0% of runs, 15.4% of days; KS 8.5% of runs, 13.7% of days (`docs/drift_thresholds_agent_windows.md`)
- [ ] Set B ratio alarm rate: 24.0% of runs, 27.5% of days, naive stand-in (`docs/drift_thresholds_agent_windows.md`)
- [ ] 30 rows per run; 24 hours with actuals needed (provisional); at most one training request per 24 hours (`docs/agents.md`)
- [ ] 180 statistics logged, 0 triggered, 32 model checks skipped for lack of data (`docs/agent_performance.md`)
- [ ] TODO: model error ratios from the champions' own errors once enough actuals exist

## 10 Alerts

### What this section must cover
- [ ] Each rule, its levels and where the limit comes from
- [ ] Which limits you confirm, and why
- [ ] Why rain alerts may rarely fire
- [ ] Link to alert quality in section 8

### Source docs
- `docs/alert_rules.md`
- `docs/agent_performance.md` (Alerts, Alert quality)
- `scripts/alert_thresholds.py`

### Numbers to quote
All limits in `docs/alert_rules.md` are still marked "proposed, to be confirmed by Humna".
- [ ] US AQI 101 / 151 / 201; UV 6 / 8 / 11 (`docs/alert_rules.md`)
- [ ] Heat 34.6 / 35.7 / 37.3 C; cold 15.2 / 14.5 / 12.6 C (`docs/alert_rules.md`)
- [ ] Wind 5.5 / 5.9 / 6.5 m/s (`docs/alert_rules.md`)
- [ ] Rain 1.0 / 7.0 / 15.0 mm in an hour, with probability 64% (`docs/alert_rules.md`)
- [ ] A 30% probability limit would have kept 57 of 64 past hours with 1 mm or more (`docs/alert_rules.md`)
- [ ] TODO: your confirmation of each limit

## 11 Explainability

### What this section must cover
- [ ] SHAP (global) and LIME (one hour), in your own words
- [ ] Method per model family, and the two-part rain model
- [ ] What the explanations cannot say
- [ ] One example chart you can explain

### Source docs
- `docs/explainability.md`
- `docs/model_results_ml.md` (Random Forest feature importances)
- `scripts/compute_explanations.py`

### Numbers to quote
- [ ] 8 champions explained, 609 rows, origin 2026-12-22 09:00 UTC (`docs/explainability.md`)
- [ ] Global SHAP over the last 168 rows; LIME with 5,000 samples (`docs/explainability.md`)
- [ ] LIME fit (R squared): 0.70 to 0.95 LSTM, 0.77 to 0.99 forests, 0.50 rain model (`docs/explainability.md`)
- [ ] LSTM SHAP check: correlation 0.96 to 0.99, error 9 to 17% on average, `aqi` and `wind_dir` only (`docs/explainability.md`)
- [ ] TODO: top inputs per target from the stored explanations

## 12 Dashboard and deployment

### What this section must cover
- [ ] The pages and what each shows
- [ ] The snapshot design: why the public app holds no key, and what that costs
- [ ] Stale-data warnings, AQI and UV categories, rain wording, attribution
- [ ] The scheduled workflows
- [ ] The public link and a screenshot

### Source docs
- `docs/dashboard.md`
- `docs/deployment.md`
- `README.md` (Scheduled workflows)
- `.github/workflows/`

### Numbers to quote
- [ ] Snapshot about 157,000 bytes, limit 2,000,000 (`docs/dashboard.md`)
- [ ] App cache 5 minutes; warning when the export is over 8 hours old (`docs/dashboard.md`)
- [ ] Observation stale warning over 3 hours (`docs/dashboard.md`)
- [ ] TODO: public dashboard URL (`README.md` still says it will be added)
- [ ] TODO: confirmation that the app is deployed (`docs/pipeline_log.md` last says not yet)

## 13 Issues and fixes

### What this section must cover
For each issue: symptom, cause (say if not verified), fix, how it was checked.
- [ ] Upsert `ClassCastException` and version 2
- [ ] Workflow login failures
- [ ] Missing hours and empty targets
- [ ] Scheduled runs not happening every hour
- [ ] Hudi `ArrayIndexOutOfBoundsException` and retries
- [ ] False success while a materialization job hung
- [ ] Naive baseline definition was wrong
- [ ] CI import path
- [ ] LLM HTTP 401
- [ ] Which of these you found or fixed yourself, and what you learned

### Source docs
- `docs/pipeline_log.md`
- `docs/data_quality.md`
- `docs/baseline.md`
- `docs/agents.md` (Known limits)

### Numbers to quote
- [ ] 26 cron slots, one scheduled run after the first success (`docs/pipeline_log.md`)
- [ ] Retry: up to 3 attempts, 120 seconds apart (`docs/pipeline_log.md`)
- [ ] Hung job ended `KILLED` after 9 h 58 min (`docs/pipeline_log.md`)
- [ ] Guard: waits up to 10 minutes for the last job (`docs/pipeline_log.md`)
- [ ] New baseline has lower RMSE in 16 of 16 cases (`docs/baseline.md`)
- [ ] CI fix verified with 78 tests passing (`docs/pipeline_log.md`)

## 14 Limits

### What this section must cover
- [ ] Data is model output, not station measurements
- [ ] The 24-hour-ahead design does not use the newest observation
- [ ] Short validation windows, few wet hours
- [ ] Small samples for agent and alert results
- [ ] Free-tier services and delayed schedules
- [ ] What you would do next

### Source docs
- `docs/source_audit.md`
- `docs/training.md` (Known limitations)
- `docs/agents.md` (Limits of the forecast, Known limits)
- `docs/alert_rules.md` (Limits of these rules)
- `docs/explainability.md` (Verified and not verified)
- `docs/agent_performance.md`

### Numbers to quote
- [ ] Validation window 30 days, one season (`docs/training.md`)
- [ ] 9 wet hours in the last 30 days at that run (`docs/model_registry.md`)
- [ ] 5 checked alerts (`docs/agent_performance.md`)
- [ ] Forecast can be up to 24 hours behind the newest observation by design (`docs/agents.md`)

## 15 Soak test results

### What this section must cover
- [ ] What the soak test is: start, end, what must run, pass criteria
- [ ] Runs expected against runs that happened, per workflow
- [ ] Failures, data gaps, stale periods
- [ ] LLM call failures and fallbacks during the period
- [ ] Alerts and alert quality during the period
- [ ] Drift results during the period

### Source docs
- No soak test document exists in the repo yet
- GitHub Actions run history (`gh run list`)
- `scripts/check_continuity.py`
- `scripts/agent_performance.py`, which writes `docs/agent_performance.md`

### Numbers to quote
- [ ] TODO: start and end time of the soak test
- [ ] TODO: ingestion runs expected, succeeded, failed
- [ ] TODO: training, agents and publish runs, succeeded and failed
- [ ] TODO: missing hours and duplicates in the period
- [ ] TODO: LLM attempts, failures, template share
- [ ] TODO: alerts raised, hit, miss, not checkable
- [ ] TODO: drift checks triggered

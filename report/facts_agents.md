# Facts for report sections 8 to 12 and 14

Collected on 27 December 2026 from the repository, the public branch
`dashboard-data` (commit `6262a64`) and the GitHub run list. No Feature Store
access. VERIFIED = read in the code, docs, branch or run list named. NOT
VERIFIED = not established by anything read. TODO = no number found. Module
names without a folder are under `src/agentweather/`.

`docs/alert_rules.md` has an uncommitted change (not made by this task); section
10 cites the working copy.

## 8. Agents and agent performance

### Order and state

- Four LangGraph nodes, run once per run in this order: forecast, alert, report, drift. VERIFIED, `agents/graph.py:10-28`, `docs/agents.md:3-12`
- A node never raises into the graph: the exception class is recorded and one failure row written. VERIFIED, `agents/guard.py:8-18`
- State (`RunState`): run_id, started_at, forecast, features, ledger, alerts, report, drift, train_needed, problems (appended to by every node). VERIFIED, `agents/state.py:13-24`
- Dependencies (readers, champion loader, generate, log buffer, clock) are injected so tests use fakes. VERIFIED, `agents/state.py:27-44`
- Schedule every 3 hours at minute 7; one run at a time. VERIFIED, `.github/workflows/agents.yml:8`, `.github/workflows/agents.yml:23-25`, commit `95e4548`

### LLM fallback chain and Groq limits

- Level 0 Groq `openai/gpt-oss-120b`, level 1 Groq `openai/gpt-oss-20b`, level 2 reserved and empty, level 3 template text built from the numbers. VERIFIED, `llm/client.py:20-31`, `docs/llm_fallback.md:6-11`
- `generate` never raises; 20 s timeout; one wait of at most 5 s after the first HTTP 429. VERIFIED, `llm/client.py:117-172`, commit `c42e18b`
- Limits per model: 10 requests a minute, 100 a day, 8,000 tokens a minute, 200,000 a day. Read on 20 December 2026. VERIFIED as recorded, `docs/llm_fallback.md:22-33`
- That these are the free-plan figures is an inference; the page tab was not identified. NOT VERIFIED, `docs/llm_fallback.md:30-33`
- Limits apply to the whole organization; both models are one provider, so a bad key or outage stops both. VERIFIED as recorded, `docs/llm_fallback.md:41-43`

### What is logged where

| Table | Written by | Holds |
|---|---|---|
| `forecast_ledger` | forecast node | 192 rows a run (8 x 24), actuals filled in later |
| `alert_log` | alert node | rule alerts, rule reason and message text |
| `weather_report_log` | report node | the report, provider, model, level |
| `drift_log` | drift node | 30 statistics a run |
| `agent_call_log` | LLM client | every attempt |
| `agent_failure_log` | client and nodes | failed attempts, template fallbacks, node errors, rejected texts |

- VERIFIED, `docs/agents.md:20-29`, `docs/agents.md:64-65`, `docs/agents.md:108-109`, `docs/llm_fallback.md:55-62`
- Rows are buffered and written once per table at the end of the run; a failed write keeps rows in `logs/` and the artifact `unsent-logs` for 7 days. VERIFIED, `docs/agents.md:130-139`
- Prompts and responses are cut at 4,000 characters and secret-named environment values removed. VERIFIED, `docs/llm_fallback.md:58-60`
- Measured 22 December, local: 6 writes of 106 to 124 s, whole run 812 s. VERIFIED as recorded, `docs/agents.md:141-142`

### Freshness guard

- Newest feature row over 6 hours old: no forecast, one failure row, alert and report skipped; drift still runs. VERIFIED, `agents/forecast_agent.py:12`, `agents/forecast_agent.py:35-39`, `agents/forecast_agent.py:135-141`
- In a degraded run the same 6 hour limit applies to the Open-Meteo data. VERIFIED, `agents/degraded.py:69-82`

### Weather report check

- Accepted only if 200 to 1500 characters, has a digit, has no placeholder, and every number is in the facts given (rounding allowed; "24" always allowed). VERIFIED, `agents/report_agent.py:14-49`, commit `082e601`
- A rejected text is replaced by the numeric template and logged as `SanityCheckFailed`. VERIFIED, `agents/report_agent.py:119-124`
- Cannot catch: a real number used for the wrong thing (first real report used the 10:00 humidity, 44 %, as "later in the day"). VERIFIED as recorded, `docs/agents.md:46-50`
- By reading the code, it also does not check non-numeric claims such as trends or "observed" wording; only the prompt asks for that. VERIFIED, `agents/report_agent.py:95-106`
- The call log counts a rejected answer as a success. VERIFIED, `docs/agents.md:160-161`

### Performance, measured 27 December 2026

Run of `scripts/agent_performance.py` (fetching the branch; output sent to a
temporary file so `docs/agent_performance.md` was not changed). Snapshot
exported 2026-12-27 05:15 UTC. All VERIFIED as output of the script.

- LLM attempts 24; delivered answers 20 (18 success, 2 template); failed attempts 4, all `HTTPError`, all on 22 December 08:40. Window 22 to 27 December
- Answered by level 0: 90.0% (18 of 20); level 1: 0 of 20; template: 10.0% (2 of 20)
- `openai/gpt-oss-120b` latency: median 0.57 s, 95th percentile 0.71 s (n=18). `openai/gpt-oss-20b`: no successful attempt
- The 22 December failures were an old Groq key answering HTTP 401. VERIFIED as recorded, `docs/agents.md:157-159`
- Alerts 16: aqi 10 (all info), temperature 6 (all warning), none severe. Wording by the model 15 of 16, template 1
- Alert check: 8 hits, 0 misses, 8 not checkable (window not fully observed). Actuals only up to 2026-12-24 17:00 UTC. Fewer than the 10 the script requires, so no conclusion on quality
- Reports counted from calls 10: model answer accepted 9, rejected 0 (failure rows kept 7 days), template 1
- Drift: 300 statistics (10 runs of 30), 0 triggered, 0 training requests; 220 data, 80 model, of which 64 had not enough data; 32 rows marked "skipped: degraded mode"
- These are small samples from a few days

## 9. Drift

### Measures and windows

- PSI: ten equal-share bins from the reference window (fewer for mostly-zero variables). KS: largest gap between cumulative distributions; the p-value is not used. Error ratio: recent RMSE over validation RMSE. VERIFIED, `drift.py:25-52`, `drift.py:78`, `docs/drift_thresholds.md:12-25`
- Data drift: 8 targets (wind direction as sine and cosine) plus `pm2_5_ug_m3` and `pm10_ug_m3`; last 168 h against the 168 h before. VERIFIED, `agents/drift_agent.py:29-48`, `agents/drift_config.py:16-17`
- Model drift: per target, RMSE of the last 168 h of ledger rows with actuals over the champion's registry validation RMSE; at least 24 hours with actuals (provisional). VERIFIED, `agents/drift_agent.py:51-74`, `agents/drift_config.py:20`
- Triggered means above the threshold; it prints a warning and never fails the run. VERIFIED, `agents/drift_agent.py:19-20`, `agents/drift_agent.py:110-118`

### Chosen thresholds

Chosen by Humna on 23 December 2026: PSI and KS each variable's own p99, error
ratio each target's own p95. VERIFIED, `agents/drift_config.py:31-71`,
`docs/agents.md:92-97`, commit `2bf6e4e`

| Variable | PSI | KS | Error ratio |
|---|---:|---:|---:|
| aqi | 9.022 | 0.923 | 1.959 |
| temperature_c | 2.583 | 0.429 | 1.950 |
| precip_mm | 1.468 | 0.357 | 17.427 (log only) |
| precip_prob | 3.385 | 0.633 | 4.813 (log only) |
| humidity_pct | 3.853 | 0.675 | 2.034 |
| uv_index | 0.299 | 0.143 | 2.295 |
| wind_speed | 3.300 | 0.619 | 1.526 |
| wind_dir (sin / cos for PSI, KS) | 4.170 / 3.085 | 0.690 / 0.571 | 1.957 |
| pm2_5_ug_m3 | 4.665 | 0.734 | none |
| pm10_ug_m3 | 5.696 | 0.788 | none |

- Humna's written justification: written, in `docs/drift_thresholds.md`, section "Humna's choice"
- History used: 17,624 hourly rows to 14 December; checks every 3 hours gave 5,763 check times, strongly correlated. VERIFIED, `docs/drift_thresholds_agent_windows.md:7-8`
- Set C (p99) would have alarmed on 15.4% of days for PSI and 13.7% for KS; no labelled drift, so these are alarm rates, not error rates. VERIFIED, `docs/drift_thresholds_agent_windows.md:59-66`
- The usual PSI cut-off of 0.25 is exceeded in 65.5% of week-to-week checks here. VERIFIED, `docs/drift_thresholds.md:94-96`

### Training switch and dispatch test

- `DRIFT_TRAIN_ENABLED = False`: drift is logged, `train_needed` is never set. VERIFIED, `agents/drift_config.py:12`, `agents/drift_agent.py:87-99`
- If on: `train_needed` unless a request was logged in the last 24 h; job `train_on_drift` then starts `train.yml`. VERIFIED, `agents/drift_agent.py:100-107`, `.github/workflows/agents.yml:77-93`
- Live dispatch test, 23 December: Agents run `51298150550` (09:29:02 UTC, `test_dispatch`, commit `9b77b6e`) succeeded, job `train_on_drift` succeeded and `agents` was skipped; Daily training run `51298187325` started by `workflow_dispatch` 12 s later and succeeded. VERIFIED, GitHub run list
- `docs/agents.md:166-170` said no workflow had dispatched another; fixed in commit `2221d5d`

## 10. Alerts

Levels info, warning, severe; lowest value of each. VERIFIED, `alerts.py:18-29`,
`docs/alert_rules.md:12-20`, commit `2b4c91d`

| Rule | info | warning | severe | Basis |
|---|---:|---:|---:|---|
| US AQI | 101 | 151 | 201 | US EPA band starts |
| UV index | 6 | 8 | 11 | High, Very High, Extreme |
| Heat, C or above | 34.6 | 35.7 | 37.3 | p90, p95, p99 of daily maxima |
| Cold, C or below | 15.2 | 14.5 | 12.6 | p10, p5, p1 of daily minima |
| Wind, m/s | 5.5 | 5.9 | 6.5 | p90, p95, p99 of daily maxima |
| Rain, mm in an hour | 1.0 | 7.0 | 15.0 | p95, p99, p99.9 of wet hours |

- Rain also needs probability of at least 64% in the same hour. VERIFIED, `alerts.py:29`, `docs/alert_rules.md:20`
- One alert per rule, at the highest level reached; AQI and UV rounded first. VERIFIED, `docs/alert_rules.md:3-6`, `docs/alert_rules.md:22-23`
- Status: the working copy says thresholds and advice were confirmed by Humna on 27 December, `docs/alert_rules.md:8`. That change is not committed, and `alerts.py:3` still says "proposed"
- Three audiences: Public, Sensitive groups, Outdoor workers. VERIFIED, `alerts.py:56`, `docs/alert_rules.md:27-33`, commit `2e958ea`
- Rules decide the hazard; one LLM call words all alerts; the answer is refused if a label or sentence end is missing or a number is new (`WordingMismatch`). Whether the advice is sound is not checked. VERIFIED, `agents/alert_agent.py:31-76`, `docs/alert_rules.md:35-39`
- Threshold data: 17,624 rows, 733 complete days, 1,255 wet hours, model output not station data. VERIFIED, `docs/alert_rules.md:56-59`
- Limits: percentiles show rarity, not harm; rain alerts may rarely fire; a smooth forecast may miss peaks (not measured). VERIFIED, `docs/alert_rules.md:70-77`

## 11. Explainability

- SHAP and LIME for the 8 champions, computed offline and stored in group `explanations`; the dashboard loads no model. VERIFIED, `docs/explainability.md:3-7`, commit `48d26d0`
- SHAP: global, mean absolute value over 168 origin rows. LIME: local, the newest row, with R squared (`fit_score`). Neither is cause and effect or a measure of accuracy. VERIFIED, `docs/explainability.md:14-27`, `docs/explainability.md:82-88`
- Methods: tree SHAP for forests, gradient SHAP for LSTMs, two SHAP outputs and a wet-probability LIME for the hurdle, sin and cos for `wind_dir`. VERIFIED, `docs/explainability.md:29-56`
- LSTM SHAP accuracy, measured for `aqi` and `wind_dir` only (168 windows, 100 samples): correlation 0.96 to 0.99 with the model's output difference, mean miss 9 to 17 percent (23 and 12 percent with 50 windows). VERIFIED as recorded, `docs/explainability.md:69-73`
- Other LSTM targets: TODO, not measured
- LIME R squared: 0.70 to 0.95 LSTM, 0.77 to 0.99 forests, 0.50 hurdle. VERIFIED as recorded, `docs/explainability.md:74-76`
- The published explanations have origin 2026-12-23 06:00 UTC. They explain `aqi` v1, `temperature_c` v1, `wind_speed` v1 and `wind_dir` v3, while the registry table shows v2, v2, v2 and v4: four of eight are for older models. VERIFIED from `explanations.csv` and `model_table.csv` on the branch
- `explain.yml` is manual only; two manual runs succeeded on 23 December. VERIFIED as recorded, `docs/pipeline_log.md:665`. `docs/explainability.md:148` said it had not been run; fixed in commit `2221d5d`

## 12. Dashboard and deployment

- Pages: Home, Forecast, Weather report, Agent activity, EDA, Model performance, Explainability, Drift. VERIFIED, `app/pages/`, `docs/dashboard.md:119-128`
- Backends: `feature_store` (default), `snapshot`, `sample`; no silent fallback to sample data. VERIFIED, `docs/dashboard.md:33-39`
- Snapshot design: a workflow exports CSV files and `manifest.json` to branch `dashboard-data`; the app reads them and holds no key. VERIFIED, `docs/deployment.md:3-10`, commits `846da03`, `744d0a3`
- The export follows successful runs of ingestion, Agents, Explanations or Daily training; each push replaces the branch with one commit. VERIFIED, `.github/workflows/publish_dashboard_data.yml:7-8`, `docs/deployment.md:112-118`
- It refuses on a failed read or secret-like text; size limit 2,000,000 bytes. VERIFIED, `scripts/export_dashboard_data.py:36-42`, `docs/dashboard.md:69-71`
- Recent rows only: 48 h observations, 7 days alerts and calls, 30 days drift. VERIFIED, `scripts/export_dashboard_data.py:28-32`
- Snapshot on 27 December: mode `degraded`; 48 observations, 192 forecast rows, 384 history rows, 16 alerts, 1 report, 24 calls, 6 failed, 300 drift rows, 609 explanation rows, 8 models. VERIFIED, `manifest.json` on the branch
- App caches files 5 minutes and warns when the export is over 8 hours old. VERIFIED, `docs/dashboard.md:55-58`
- Public app address and whether it is deployed: NOT VERIFIED (`README.md` says "to be added")

## 14. Degraded mode and limits

### Degraded mode

- Cause: Hopsworks free-tier compute used up; writes refused, reads and model downloads work. VERIFIED as recorded, `docs/degraded_mode.md:3-5`, commit `f6e93e0`
- Triggers: newest feature row over 6 h old or unreadable (features built in memory from 16 days of Open-Meteo), or `FEATURE_STORE_WRITES=off` (no write attempted). VERIFIED, `agents/degraded.py:32-35`, `agents/degraded.py:85-111`
- Data drift still runs; model drift is skipped; training is never requested. VERIFIED, `agents/degraded.py:141-162`
- Results reach the dashboard through the `unsent-logs` artifact laid over the export. VERIFIED, `docs/degraded_mode.md:41-57`, commit `910f037`
- On 27 December the newest stored feature row was 2026-12-23 20:00 UTC. VERIFIED, `manifest.json`
- A manual Agents run on 26 December (`51935041221`) succeeded. VERIFIED, GitHub run list
- No script replays unsent rows yet. VERIFIED, `docs/degraded_mode.md:25-28`

### Parity of in-memory and stored features

Compared on 24 December over 343 shared hours. VERIFIED as recorded,
`docs/degraded_mode.md:72-91`

| Feature | Largest difference | Hours that differ |
|---|---:|---:|
| aqi | 8 | 8 |
| pm2_5_ug_m3 | 14.4 | 9 |
| pm10_ug_m3 | 21.1 | 9 |
| temperature_c | 0.1 | 2 |
| humidity_pct | 1 | 1 |
| wind_speed | 0.26 | 3 |
| wind_dir (degrees) | 3 | 2 |
| precip_mm, precip_prob, uv_index | 0 | 0 |

- Differences are from Open-Meteo revising recent hours; calendar features and imputation flags were identical; `is_forecast_row` differed in 17 rows (models do not use it)

### Limits

- Direct 24-hour models: the forecast for hour T uses the row at T minus 24 h, so it does not see the newest observation. VERIFIED, `docs/agents.md:119-126`, `docs/training.md:129-130`
- Small validation sets: the version 1 champions of `precip_mm`, `precip_prob` and `uv_index` have stored metrics on 120 rows only. VERIFIED as recorded, `report/facts_models.md:115`, `report/facts_models.md:126`, `report/facts_models.md:147`
- Every candidate is now scored on all validation rows. VERIFIED, `docs/model_config.md:13`, commit `0fa831f`
- How much noise 120 rows adds to RMSE: TODO, not measured
- Champions are picked and reported on the same rows; 30-day windows cover one season. VERIFIED, `docs/training.md:122-126`
- Rain models favoured: registered `precip_mm` and `precip_prob` models were trained on part of the rows they are scored on (1,761 of 2,496 on 20 December; 1,760 of 2,568 on 23 December). VERIFIED as recorded, `docs/pipeline_log.md:622-623`, `report/facts_models.md:190`
- Drift error-ratio thresholds come from a naive-forecast proxy, not the champions' own errors. VERIFIED, `docs/drift_thresholds_agent_windows.md:9`, `agents/drift_config.py:60-61`
- Air quality and weather are model output, not station measurements; air-quality resolution about 45 and 11 km, three-hourly. VERIFIED, `docs/source_audit.md:31-43`
- GitHub can delay or skip scheduled runs. VERIFIED, `docs/training.md:135`

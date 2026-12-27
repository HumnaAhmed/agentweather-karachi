# Facts for report sections 1 to 4

Collected on 27 December 2026 from the repository only. No Feature Store access.
VERIFIED = read in the code or docs named (it says what the file says; it is not
a fresh live check). NOT VERIFIED = not established by anything read. TODO = no
number found. Paths are from the repository root; `ingest.py` and other module
names are under `src/agentweather/`.

## 1. Overview

- City: Karachi, latitude 24.8607, longitude 67.0011, time zone name Asia/Karachi. VERIFIED, `config.py:4-7`
- Student project that prepares hourly weather and air-quality forecasts, Open-Meteo as the single data source. VERIFIED, `README.md:3-4`
- Forecast horizon is 24 hours. VERIFIED, `features.py:59`, `splits.py:10`
- First commit 9 December 2026. VERIFIED, commit `2a454d6`

The 8 targets (`config.py:9-18`) and units. All VERIFIED in `docs/units.md:5-14`:

| Target | Unit | Open-Meteo variable |
|---|---|---|
| `aqi` | US AQI index, 0 to 500 | `us_aqi` |
| `temperature_c` | degrees Celsius | `temperature_2m` |
| `precip_mm` | mm, preceding-hour amount | `precipitation` |
| `precip_prob` | percent | `precipitation_probability` |
| `humidity_pct` | percent, relative | `relative_humidity_2m` |
| `uv_index` | UV index, no unit | `uv_index` |
| `wind_speed` | m/s at 10 m | `wind_speed_10m` |
| `wind_dir` | degrees 0 to 360 at 10 m | `wind_direction_10m` |

- Variable mapping: VERIFIED, `sources/open_meteo.py:23-36`; preceding-hour amount: `docs/source_audit.md:21`
- A live response reported the same units, and stored wind speeds matched a fresh m/s request (checked 20 December). VERIFIED as recorded, `docs/units.md:17-21`
- Supporting inputs, not targets: `pm2_5_ug_m3`, `pm10_ug_m3` (micrograms per cubic metre). VERIFIED, `sources/_common.py:14`, `docs/units.md:15`
- US EPA AQI: the project uses `us_aqi`, not `european_aqi`, values not rescaled. The brief says 1 to 500; the value 0 is kept as valid. VERIFIED, `docs/source_audit.md:66-69`, `README.md:8-9`

## 2. Data sources

Endpoints (VERIFIED, `sources/open_meteo.py:19-21`):

- Live weather: `https://api.open-meteo.com/v1/forecast`
- Air quality, live and history: `https://air-quality-api.open-meteo.com/v1/air-quality`
- Weather history: `https://historical-forecast-api.open-meteo.com/v1/forecast`

How they are called:

- Units requested for weather: celsius, mm, ms. VERIFIED, `sources/open_meteo.py:100-102`
- Hourly ingestion asks for 3 past days and 1 forecast day in UTC. VERIFIED, `sources/open_meteo.py:138-151`
- History is fetched in 14-day chunks. VERIFIED, `sources/open_meteo.py:22`, `sources/open_meteo.py:168-198`
- Each request is tried twice, timeouts 3 s connect and 10 s read. VERIFIED, `sources/_common.py:83-85`
- No API key; non-commercial use; limits 600 per minute, 5,000 per hour, 10,000 per day, 300,000 per month. VERIFIED from the source note (checked 9 December), `docs/source_audit.md:47-49`
- History is forecast-model history, not station observations. VERIFIED, `docs/source_audit.md:31-33`
- Air-quality underlying resolution is coarse (about 45 km and 11 km, three-hourly), so hourly values are not independent measurements. VERIFIED, `docs/source_audit.md:37-41`
- Station-level accuracy for Karachi: NOT VERIFIED, `docs/source_audit.md:42-43`
- The pricing page puts historical APIs on the Professional plan, although the no-key calls succeeded. The mentor's written requirements say UV and weather history are free, which the project takes as settling it. VERIFIED as recorded, `docs/backfill_report.md:11`, `docs/backfill_report.md:120`, commit `e896639`

Attribution:

- Licence CC BY 4.0: give appropriate credit and indicate modifications; credit Open-Meteo wherever the data is displayed. VERIFIED, `docs/source_audit.md:56-58`
- Text used in the project: "Weather data by [Open-Meteo.com](https://open-meteo.com/) (CC BY 4.0)". VERIFIED, `README.md:35-36`, `app/common.py:167`
- Whether this is the exact wording Open-Meteo requires, and whether the air-quality data needs a further credit to its model provider: NOT VERIFIED

Why not OpenWeather or AQICN:

- Replaced with Open-Meteo on the mentor's direction because those sources are paid for this project. VERIFIED, `docs/source_audit.md:73-76`, `docs/pipeline_log.md:65-69`, commit `e7ccdf6`
- Their actual pricing was not audited. NOT VERIFIED, `docs/source_audit.md:74-75`
- Fetchers for both were written and later removed. VERIFIED, commits `e21c7ad`, `318e2e7`, `8d33a67`

## 3. Pipeline

### Data window and row counts

- Backfill: 10 December 2024 00:00 to 10 December 2026 23:00 UTC, 17,544 hourly rows. VERIFIED, `docs/data_quality.md:3-5`, `docs/backfill_report.md:77-106`
- 6-month and 1-year attempts returned 4,416 and 8,784 rows. VERIFIED, `docs/backfill_report.md:23`, `docs/backfill_report.md:54`
- The download ran on 10 December and covers that whole day, so its last hours were forecast values at the time. NOT VERIFIED how many; stored 10 December values later differed from the source, `docs/data_quality.md:49-54`
- Later counts per group: 17,610 (13 December, after the gap fill), 17,624 (15 December), 17,636 (14 December 19:50 UTC check). VERIFIED as recorded, `docs/data_quality.md:58-62`, `docs/pipeline_log.md:360-361`, `docs/pipeline_log.md:399-400`
- The 17,624 and 17,636 entries conflict: the later-dated one shows fewer rows. Reason NOT VERIFIED
- Modelling split (15 December): 17,600 rows with targets; train 12,296, validation 2,616, test 2,640. VERIFIED as recorded, `docs/pipeline_log.md:370`
- Current row count: TODO

### UTC hourly alignment

- Timestamps are converted to UTC and floored to the hour. VERIFIED, `alignment.py:18-21`
- Duplicate hours: last row kept, count logged. VERIFIED, `alignment.py:27-30`
- A complete hourly range is built; missing hours become empty rows, and absent target columns are added empty. VERIFIED, `alignment.py:23-25`, `alignment.py:36-45`
- Writes require unique, whole UTC hours. VERIFIED, `store.py:71-74`

### Imputation

Every data column gets a `<column>_imputed` flag. VERIFIED, `imputation.py:101-108`

| Variable | Rule | Source |
|---|---|---|
| `temperature_c`, `humidity_pct`, `wind_speed`, `precip_prob` | linear, gaps up to 3 h | `imputation.py:11-19` |
| `aqi`, `pm2_5_ug_m3`, `pm10_ug_m3` | linear, gaps up to 6 h | `imputation.py:11-19` |
| `wind_dir` | sine and cosine interpolated (up to 3 h), angle rebuilt | `imputation.py:117-140` |
| `precip_mm` | never interpolated; zero only if gap up to 3 h with 0 on both sides | `imputation.py:142-166` |
| `uv_index` | zero at night (solar elevation at or below 0), else linear up to 3 h | `imputation.py:53-94`, `imputation.py:168-176` |

- All VERIFIED. Longer gaps stay missing; a longer gap is never partly filled. `imputation.py:22-50`, `docs/imputation.md:24-25`

Missing data found:

- Two-year backfill: 0.00% missing in all 8 targets and both particulates, 0 values imputed, 0 rows left incomplete. VERIFIED, `docs/data_quality.md:6-21`
- Store gap: 17 hours (11 December 00:00 to 16:00 UTC) fell between the backfill and the 48-hour ingestion window; 24 rows of 10 December had empty targets. Filled on 13 December with 0 values imputed. VERIFIED, `docs/data_quality.md:30-70`, commit `e35e814`
- Values imputed by the hourly runs since then: TODO (only in run logs)
- Store gap from the later write outage (section 4): TODO
- imputation by the hourly runs: how much, not measured

### Features

- Calendar: `hour`, `day`, `month`, `day_of_week`, `hour_sin`, `hour_cos`. VERIFIED, `features.py:30-36`
- Wind direction sine and cosine, if not already present. VERIFIED, `features.py:38-43`
- Rate of change: 1 h and 3 h differences for each target; wind direction uses the shortest signed angle. VERIFIED, `features.py:47-51`
- Rolling mean and standard deviation over 3, 6 and 24 rows, full window required. VERIFIED, `features.py:8`, `features.py:53-56`
- Lag: 24 h for each target. VERIFIED, `features.py:58`
- Input must be unique, increasing and exactly hourly. VERIFIED, `features.py:22-27`

Proof that features only look backward:

- Code: differences use `shift(1)` and `shift(3)`, lags `shift(24)`, rolling windows are trailing (pandas default, not centred). The only negative shift is the target. VERIFIED, `features.py:47-59`
- Test: changing a later value leaves all earlier feature rows unchanged. VERIFIED, `tests/test_features.py:26-42`
- Check run on 27 December (not a repository file): 200 random hourly rows, all target values from row 120 replaced; all 90 non-target columns up to row 119 stayed identical. VERIFIED by running it
- Limit of this proof: it covers `build_features`, not imputation. Linear interpolation and the dry-gap rain rule use the value after the gap, so an imputed hour depends on a later observation. VERIFIED, `imputation.py:32`, `imputation.py:155-160`. The backfill had no imputed values (`docs/data_quality.md:6-21`); for hourly rows: TODO

### 24-hour targets

- `target_<name>` is the value 24 rows later (t + 24 h). VERIFIED, `features.py:59`; test `tests/test_features.py:45-51`
- The newest 24 rows have empty targets and `is_forecast_row = True`; they are used only for forecasting. VERIFIED, `features.py:61`; test `tests/test_features.py:54-61`
- Training keeps only rows that are not forecast rows and have all targets. VERIFIED, `splits.py:19-22`
- Rows within 24 h of the next split are dropped so a target does not reach into it. VERIFIED, `splits.py:39-41`
- Ingestion rejects a batch where a forecast row has a target or an older row lacks one. VERIFIED, `ingest.py:99-104`

### Ingestion behaviour

- Schedule: minutes 17 and 47 of every hour, manual start allowed, 45 minute limit, runs do not overlap. VERIFIED, `.github/workflows/ingest.yml:5-19`, commit `e4ddae9`
- Future hours are discarded; 72 past hours are required; the newest 48 are upserted into both groups (24 now have known targets, 24 are forecast rows). VERIFIED, `ingest.py:30-31`, `ingest.py:57-70`, `docs/ingestion.md:11-14`
- Fails without writing if required values or recent rolling and lag features are incomplete. VERIFIED, `ingest.py:72-96`
- The whole fetch and prepare step is tried twice. VERIFIED, `ingest.py:32`, `ingest.py:119-153`
- Each upsert is tried up to 3 times, 120 s apart, for a failed Hopsworks job or HTTP 500, 502, 503, 504. VERIFIED, `ingest.py:33-36`, `ingest.py:169-175`, commits `0a827a9`, `c7c7b95`
- Guards: wait up to 10 minutes for an unfinished materialization job, and fail if the client skips the job. VERIFIED, `ingest.py:185-230`, `ingest.py:276-280`, commit `6587871`
- Order: observations group first, then features. VERIFIED, `ingest.py:330-342`
- Error messages are redacted to class names and numeric codes. VERIFIED, `ingest.py:156-166`, `ingest.py:353-355`
- Hours missed for longer than 48 h are not filled automatically; `scripts/check_continuity.py` finds them and `scripts/backfill_gap.py YYYY-MM-DD` rewrites from a date. VERIFIED, `docs/ingestion.md:24-27`, `scripts/backfill_gap.py:16-39`
- Current health of the scheduled runs: NOT VERIFIED (not checked for this file)

### Backfill behaviour

- Feasibility check tried 6 months, 1 year, 2 years, in 14-day requests with 1 s between them. VERIFIED, `docs/backfill_report.md:9`, `docs/pipeline_log.md:96-108`
- Upload reads the two saved CSVs, aligns, imputes, builds features, upserts, then reads back and checks counts, unique keys and three sample rows. VERIFIED, `scripts/upload_feature_store.py:32-74`
- First upload read back 17,544 rows per group with no duplicates. VERIFIED as recorded, `docs/pipeline_log.md:202-204`
- Raw CSVs are under `data/raw/` and not committed. VERIFIED, `docs/backfill_report.md:9`

## 4. Feature Store

### Main groups

| Group | Version | Contents |
|---|---|---|
| `karachi_observations` | 2 | aligned, imputed source values, wind sine and cosine, imputation flags |
| `karachi_features` | 2 | the above plus calendar features, differences, rolling values, lags, 8 targets, `is_forecast_row` |

- VERIFIED, `store.py:16-19`, `docs/feature_store.md:21-24`
- Primary key, event time and Hudi precombine key are all `ts_epoch`; offline only, Hudi, streaming writes. VERIFIED, `store.py:137-159`
- `ts_epoch` is bigint UTC epoch seconds derived from `timestamp_utc`; each row has `city = "Karachi"`. VERIFIED, `store.py:77`, `store.py:107-108`, `docs/feature_store.md:3-8`
- Upsert, so rewriting an hour replaces its row. VERIFIED, `store.py:162-167`
- `wind_dir` is stored as bigint, rounded to whole degrees. VERIFIED, `store.py:127-130`

Why bigint:

- Version 1 was keyed on the timestamp column. Inserts worked, but any write that had to merge a row failed with `ClassCastException: java.time.Instant cannot be cast to java.lang.Long` in Hudi's record merger. Version 2 uses `ts_epoch`. Version 1 is kept and no longer written. VERIFIED, `docs/pipeline_log.md:263-282`, `docs/feature_store.md:14-17`, commit `9d0c007`

### Six log groups

All version 1, offline Hudi, bigint key and bigint `created_at`; no timestamp columns. VERIFIED, `logstore.py:25`, `logstore.py:46-92`, `docs/feature_store.md:36-50`, commit `268f97f`

| Group | Key | Contents |
|---|---|---|
| `forecast_ledger` | `forecast_id` | forecast values, later the actuals (merges on `updated_at`) |
| `agent_call_log` | `event_id` | every LLM attempt |
| `agent_failure_log` | `event_id` | attempts that failed or used the template |
| `drift_log` | `event_id` | drift checks |
| `alert_log` | `event_id` | alerts |
| `weather_report_log` | `event_id` | written reports |

- A failed write does not raise; rows are kept in `logs/<table>_unsent.csv`. No replay script yet. VERIFIED, `logstore.py:170-196`, `docs/degraded_mode.md:25-28`
- Each group holds one test row (key 1, dated 1 January 2000) that readers skip. VERIFIED, `docs/feature_store.md:85-89`

### Explanations group

- `explanations`, version 1, key `event_id`, one table for SHAP, LIME and permutation importance of the champion models. VERIFIED, `explain/table.py:12-31`, commit `48d26d0`
- First write 609 rows. VERIFIED as recorded, `docs/pipeline_log.md:664`

### Write outage and degraded mode

- When the Hopsworks free-tier compute is used up, writes are refused while reads and Model Registry downloads still work. VERIFIED as recorded, `docs/degraded_mode.md:3-5`
- Degraded mode (agents run) builds features in memory from 16 days of Open-Meteo data when stored features are over 6 h old or unreadable; the `FEATURE_STORE_WRITES=off` variable stops agent writes only. Ingestion and training still try to write. VERIFIED, `docs/degraded_mode.md:9-21`, commit `f6e93e0`
- Start, end and length of the outage: TODO

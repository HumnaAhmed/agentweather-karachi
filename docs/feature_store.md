# Hopsworks feature-store schema

The project writes two version-2 offline feature groups in Hudi format, using
Hopsworks' Python streaming-write API. Both use `ts_epoch` (bigint, UTC epoch
seconds of `timestamp_utc`) as the primary key, event-time column, and Hudi
precombine key. `timestamp_utc` is an ordinary timestamp column, and every row
has `city="Karachi"`. Inserts use Hopsworks' `upsert` operation so
reprocessing an hour replaces its row rather than adding a duplicate.

`store.to_stored_schema` derives `ts_epoch` and casts every outgoing frame to
the group's stored column types and order before an insert. `wind_dir` is
stored as bigint, so interpolated directions are rounded to whole degrees.

Version 1 of both groups is keyed on `timestamp_utc`. It is kept unchanged and
is no longer written: any upsert that had to merge an existing row failed with
a `ClassCastException` on the timestamp ordering field (see
`docs/pipeline_log.md`).
Hopsworks documents that an existing row with the same primary key is updated
on offline writes. See the [Feature Group creation guide](https://docs.hopsworks.ai/latest/user_guides/fs/feature_group/create/).

| Group | Contents |
|---|---|
| `karachi_observations` | Aligned and imputed source values, wind-direction sine/cosine values, and boolean `<column>_imputed` indicators. |
| `karachi_features` | All original observation columns and imputation indicators, calendar/time features, differences, trailing rolling statistics, 24-hour lags, all eight `target_<name>` columns, and `is_forecast_row`. |

Both groups are created with online storage disabled; the current pipeline
uses the offline feature store. Missing target values in the final 24 rows
are retained and correspond to `is_forecast_row=True`.

The two-year backfill upload reads `data/raw/karachi_weather_2_years.csv` and
`data/raw/karachi_air_quality_2_years.csv`, combines their timestamp-aligned
fields, then applies `align_hourly`, `impute_missing`, and `build_features`.
The uploader reads both groups back and verifies row counts, timestamp
uniqueness, and representative rows against the prepared frames.

## Log groups

Six more offline Hudi groups, all version 1, defined in
`src/agentweather/logstore.py`. Each has a bigint primary key and the bigint
event time `created_at`. No column is a timestamp: every time is UTC epoch
seconds, for the reason given above for version 1.

| Group | Key | Contents | Columns besides the key and `created_at` |
|---|---|---|---|
| `forecast_ledger` | forecast_id | Forecast values, then actuals | updated_at, origin_time_utc, target_time_utc, horizon_hours, metric, value, model_name, model_version, actual_value, abs_error |
| `agent_call_log` | event_id | Every LLM attempt | agent, purpose, provider, model, prompt, response, latency_ms, status, error, http_status, fallback_level |
| `agent_failure_log` | event_id | Attempts that failed or used the template | as `agent_call_log` |
| `drift_log` | event_id | Drift checks | kind, metric, statistic_name, statistic, threshold, triggered, window_description, action |
| `alert_log` | event_id | Alerts | metric, level, hours, first_hour, last_hour, peak_value, threshold, reason, message_text |
| `weather_report_log` | event_id | Written reports | text, provider, model, fallback_level, forecast_origin_time |

All columns the dashboard reads (`GROUPS` and `COLUMNS` in
`dashboard_data.py`) are present under the same names.

Differences from the column names first suggested for these groups:

| Suggested | Used | Why |
|---|---|---|
| target_time | target_time_utc | dashboard name |
| predicted_value | value | dashboard name |
| (none) | origin_time_utc | dashboard needs it to pick the newest forecast |
| (none) | updated_at | decides which row wins when actuals are added |
| agent name | agent | dashboard name |
| error class | error | dashboard name |
| target_or_feature | metric | dashboard name |
| statistic value | statistic (name in statistic_name) | dashboard name |
| action taken | action | dashboard name |
| report_text | text | dashboard name |
| (none) | alert_log.hours | dashboard name; text in Karachi time |

`forecast_ledger` merges on `updated_at`: write the actual value with the same
`forecast_id` and a later `updated_at`, and every other column unchanged.

### Writing

`logstore.write_rows(table, rows)` upserts through ingestion's retry and
materialization guards. It never raises: on failure it logs the error type,
keeps the rows in `logs/<table>_unsent.csv` and returns False. Kept rows are not
resent automatically. Each write waits for a materialization job (minutes), so
collect rows and write once per run; `logstore.FeatureStoreSink` does that for
LLM call records.

### Test rows

`python scripts/create_log_tables.py` wrote one row to each group with key 1,
date 1 January 2000 and the text "TEST ROW, not real data". They cannot be
removed from here: deleting rows from a Hudi group needs the Spark engine.
Readers should skip rows dated 1 January 2000. The dashboard does not do this
yet, so these rows show on its pages until it does.

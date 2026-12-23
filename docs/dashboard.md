# Dashboard

The dashboard reads everything through `src/agentweather/dashboard_data.py`,
which returns plain pandas frames and does not import Streamlit or Plotly.
The pages are `app/streamlit_app.py` and `app/pages/`.

## Run it locally

In PowerShell, from the project folder. Use `py -m uv` if `uv` is not on PATH.

```powershell
uv sync --locked --group train --group app
```

With sample data, which needs no account:

```powershell
$env:DASHBOARD_BACKEND = "sample"
uv run --group app streamlit run app/streamlit_app.py
```

With the Feature Store (the default):

```powershell
Remove-Item Env:DASHBOARD_BACKEND -ErrorAction SilentlyContinue
uv run --group app streamlit run app/streamlit_app.py
```

The `app` group is not installed by ingestion or by the tests workflow.

## Backends

| Variable | Values | Effect |
|---|---|---|
| `DASHBOARD_BACKEND` | `feature_store` (default), `snapshot`, `sample` | Where the data comes from. `sample` is small, made-up data, and is used only when set here. |
| `DASHBOARD_SNAPSHOT_URL` | an https address or a folder | Where `snapshot` reads its files. |

The `feature_store` backend never falls back to sample data: a table with no
rows gives a "No data yet" message.

The `feature_store` backend also needs `HOPSWORKS_API_KEY`,
`HOPSWORKS_PROJECT` and, for a custom instance, `HOPSWORKS_HOST`. It logs in
through `agentweather.store`, which also loads a local `.env` file. The values
are never printed. When a read fails the page shows only the error type.
A read is tried twice, and a failed read is not cached. Other results are cached
for 10 minutes.

There is one backend for the whole screen, so sample and real rows are never
mixed. Every page with sample data shows "SAMPLE DATA, not real forecasts".

## Snapshot backend

The public app uses it (see `docs/deployment.md`). It reads the CSV files and
`manifest.json` written by `scripts/export_dashboard_data.py`, needs no account,
and keeps what it fetched for 5 minutes (`SNAPSHOT_CACHE_SECONDS`). A file that
cannot be fetched gives an error on the page, never sample data. Every page ends
with the export time in Karachi time and warns when it is over 8 hours old
(`SNAPSHOT_OLD_AFTER_HOURS`).

To try it on your machine:

```powershell
uv run python scripts/export_dashboard_data.py --out $env:TEMP\aw-snapshot
$env:DASHBOARD_BACKEND = "snapshot"
$env:DASHBOARD_SNAPSHOT_URL = "$env:TEMP\aw-snapshot"
uv run --group app streamlit run app/streamlit_app.py
```

The export applies the test-row filter, refuses to write when a read fails or a
text looks like a secret, and is limited to 2,000,000 bytes (about 157,000 on
23 December 2026).

## Tables read

The six log groups are described in `docs/feature_store.md`. Names are set in
`GROUPS`, `COLUMNS` and `ALIASES`. A missing table gives an empty page; a table
without one of the columns shows a warning that names it.

All times are UTC. `created_at` may also be stored as `timestamp_utc` or
`ts_epoch`; numbers are read as epoch seconds.

Each log group holds one test row that cannot be deleted. Rows with
`created_at` 946684800 (1 January 2000 UTC) are left out of every log table
(`TEST_ROW_CREATED_AT`).

| Function | Source (version) | Columns |
|---|---|---|
| `load_forecast` | `forecast_ledger` (1) | target_time_utc, metric, value, model_name, model_version, origin_time_utc |
| `load_recent_observations` | `karachi_observations` (2) | timestamp_utc and the 8 targets |
| `load_alerts` | `alert_log` (1) | created_at, level, metric, hours, reason |
| `load_weather_report` | `weather_report_log` (1) | text, created_at, provider, model, fallback_level, forecast_origin_time |
| `load_agent_calls` | `agent_call_log` (1) | created_at, agent, provider, model, latency_ms, status, fallback_level |
| `load_failed_calls` | `agent_failure_log` (1) | created_at, agent, provider, model, status, error, fallback_level |
| `load_drift_events` | `drift_log` (1) | created_at, kind, metric, statistic_name, statistic, threshold, triggered, window_description, action |
| `load_forecast_history` | `forecast_ledger` (1), rows with an `actual_value` | target_time_utc, metric, value, actual_value, horizon_hours, origin_time_utc, model_name, model_version |
| `load_explanations` | `explanations` (1), newest `origin_time` of each metric and method | metric, model_name, model_version, method, scope, feature, importance, rank, origin_time, sample_size, fit_score, unit, created_at |
| `load_model_table` | Model Registry, newest version of `karachi_<target>` | target, model_name, model_version, family, rmse, mae, r2, baseline_rmse, baseline_mae, baseline_r2 |

## Calls and fallbacks

`agent_call_log` has one row per attempt: `status` is `success`, `failed` or
`fallback_template`, and `fallback_level` 0 is the first provider. No column
groups the attempts of one call. None is needed to count calls, because
`llm.client.generate` ends every call in exactly one `success` or
`fallback_template` row.

- **Call**: a delivered answer, that is a `success` or `fallback_template` row.
- **Fallback**: a delivered answer from `fallback_level` 1 or higher, the
  template text included.
- **Failed attempt**: a `failed` row. It is listed in the failed-calls panel and
  never counted as a call or a fallback. A failed attempt cannot be matched to
  the call it belongs to.

The share on the page is fallbacks divided by calls, for the Karachi day. A row
that was never written to the log is missing from the counts.

## What each page reads

| Page | Reads | With the Feature Store on 23 December 2026 |
|---|---|---|
| Home | `karachi_observations` | real latest observation |
| Forecast | `forecast_ledger`, `karachi_observations` | 24 hours of all 8 metrics from the 04:00 Karachi origin, with a warning that it was 10 hours old; 19 hours compared with actuals per metric |
| Weather report | `weather_report_log` | the newest report, with the origin of its forecast (04:00 Karachi) and the same warning |
| Agent activity | `alert_log`, `agent_call_log`, `agent_failure_log` | 3 alerts in the last 24 hours, 12 call attempts, 6 failed or fallback rows |
| EDA | `docs/eda/*.png`, `docs/eda_findings.md` | the fixed report, on any backend |
| Model performance | Model Registry | registered champions |
| Explainability | `explanations`, Model Registry | 609 rows: charts for all 8 metrics (origin 11:00 Karachi) |
| Drift | `drift_log` | newest check (06:11 Karachi): 30 statistics, 0 triggered, 8 model checks skipped for lack of data |

The EDA findings have no text for individual figures, so each figure is captioned
with its file name and the findings for its metric are shown above it.

## Sources shown on the pages

Every page ends with "Weather data by Open-Meteo.com", linked, under
[CC BY 4.0](https://open-meteo.com/en/licence), with the city, coordinates and
time zone.

## Categories and wording

- **US EPA AQI** ([AirNow, AQI basics](https://www.airnow.gov/aqi/aqi-basics/),
  read 20 December 2026): Good 0-50, Moderate 51-100, Unhealthy for Sensitive
  Groups 101-150, Unhealthy 151-200, Very Unhealthy 201-300, Hazardous 301 and
  higher.
- **UV index**: Low 0-2, Moderate 3-5, High 6-7, Very High 8-10, Extreme 11 and
  higher. Names and limits are those of
  [Environment and Climate Change Canada](https://www.canada.ca/en/environment-climate-change/services/weather-health/uv-index-sun-safety.html),
  read 20 December 2026. The page mentions a 2002 global standard by the World
  Health Organization. The
  [WHO question page](https://www.who.int/news-room/questions-and-answers/item/radiation-the-ultraviolet-(uv)-index),
  read the same day, names no categories and groups the index as 0-2, 3-7 and 8
  and above. WHO's 2002 practical guide could not be read (HTTP 403), so it is
  not claimed as a source.
- Values are rounded to a whole number (halves up) before a category is chosen.
- **Rain wording** is this project's own choice. Below 0.1 mm in the hour: no
  rain expected (probability under 20%), small chance of rain (under 50%), rain
  possible. From 0.1 mm: light (under 2.5 mm), moderate (under 7.6 mm) or heavy;
  "chance of" when the probability is under 50%, otherwise "likely".
- **Stale data**: a warning appears when the newest observation is more than 3
  hours old, the same limit as `scripts/forecast_now.py`.

## Forecast age

The Forecast and Weather report pages show when the forecast was made (its
origin, in Karachi time) and how old it is. Over 8 hours (`FORECAST_OLD_AFTER_HOURS`)
they show a warning, not an error: the agents run every 3 hours and GitHub can
delay a run. The Weather report page uses the origin stored in the report row
(`forecast_origin_time`).

## Past forecasts against what happened

The Forecast page compares forecasts with the actual values in the ledger for
the last 48 hours (`HISTORY_HOURS`), ending at the newest hour that has an actual.
Several runs forecast the same hour; the newest run is kept, so the forecast
shown there has a different lead time for different hours. Wind direction uses
the shortest way round the circle. A metric is shown only when at least 6 hours
(`MIN_COMPARED_HOURS`) have an actual; otherwise the page says there are not
enough actuals yet.

## Drift page

Each statistic is shown with the `threshold` stored in its own `drift_log` row and
the stored `triggered` flag. The thresholds therefore are the ones in force when
the check ran, and can differ from `drift_config.py` today. A model-drift row
whose window text says "not enough data" has no statistic and is shown as "not
checked"; the page quotes the minimum (24 hours with actuals) from that text.
A target in `ERROR_RATIO_LOG_ONLY` can be triggered and still not request
training; its action text says so.

## Explainability page

It reads the newest set of rows for each metric and method from `explanations`
(see `docs/explainability.md`). One chart per method and unit, so two units never
share an axis. LIME charts show `fit_score` beside them, with a warning below
0.6 (`LOW_FIT_SCORE`, this page's own choice). The page repeats the cautions of
`docs/explainability.md`: not cause and effect, approximate LSTM SHAP with
measured accuracy for `aqi` and `wind_dir` only, the wet-probability LIME,
the two SHAP charts of `precip_mm` and the sin/cos units of `wind_dir`.

## Tests

`tests/test_dashboard_pages.py` runs every page with Streamlit's AppTest on the
sample backend, on an empty Feature Store and on a filled one (fake groups). It is
skipped when Streamlit is not installed, so it runs only with `--group app`
(the tests workflow does not install it).

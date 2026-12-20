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
| `DASHBOARD_BACKEND` | `feature_store` (default), `sample` | Where the data comes from. `sample` is small, made-up data, and is used only when set here. |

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
| `load_weather_report` | `weather_report_log` (1) | text, created_at, provider, fallback_level |
| `load_agent_calls` | `agent_call_log` (1) | created_at, agent, provider, model, latency_ms, status, fallback_level |
| `load_failed_calls` | `agent_failure_log` (1) | created_at, agent, provider, model, status, error, fallback_level |
| `load_drift_events` | `drift_log` (1) | created_at, kind, metric, statistic, threshold, action |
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

| Page | Reads | With the Feature Store on 20 December 2026 |
|---|---|---|
| Home | `karachi_observations` | real latest observation |
| Forecast | `forecast_ledger`, `karachi_observations` | no data yet |
| Weather report | `weather_report_log` | no data yet |
| Agent activity | `alert_log`, `agent_call_log`, `agent_failure_log` | no data yet |
| EDA | `docs/eda/*.png`, `docs/eda_findings.md` | the fixed report, on any backend |
| Model performance | Model Registry | registered champions |
| Explainability | Model Registry | the registered models; no SHAP or LIME yet |
| Drift | `drift_log` | no data yet |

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

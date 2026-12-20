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

To show sample data until there is a real forecast, set
`$env:DASHBOARD_ALLOW_SAMPLE = "1"` before the run command.

The `app` group is not installed by ingestion or by the tests workflow.

## Backends

| Variable | Values | Effect |
|---|---|---|
| `DASHBOARD_BACKEND` | `feature_store` (default), `sample` | Where the data comes from. `sample` is small, made-up data. |
| `DASHBOARD_ALLOW_SAMPLE` | `1` | Use sample data while the forecast ledger cannot be read or has no rows. |

The `feature_store` backend also needs `HOPSWORKS_API_KEY`,
`HOPSWORKS_PROJECT` and, for a custom instance, `HOPSWORKS_HOST`. It logs in
through `agentweather.store`, which also loads a local `.env` file. The values
are never printed. When a read fails the page shows only the error type.
A read is tried twice, and a failed read is not cached. Other results are cached
for 10 minutes.

There is one backend for the whole screen, so sample and real rows are never
mixed. Every page with sample data shows "SAMPLE DATA, not real forecasts".

## Tables read

Only `karachi_observations` and the Model Registry existed when this was
written (20 December 2026). The columns of the other tables are what the
dashboard expects, not something that has been checked against real tables. A
missing table gives an empty page; a table without one of the columns shows a
warning that names it. Names are set in `GROUPS`, `COLUMNS` and `ALIASES`.

All times are UTC. `created_at` may also be stored as `timestamp_utc` or
`ts_epoch`; numbers are read as epoch seconds.

| Function | Source (version) | Columns |
|---|---|---|
| `load_forecast` | `forecast_ledger` (1) | target_time_utc, metric, value, model_name, model_version, origin_time_utc |
| `load_recent_observations` | `karachi_observations` (2) | timestamp_utc and the 8 targets |
| `load_alerts` | `alert_log` (1), assumed name | created_at, level, metric, hours, reason |
| `load_weather_report` | `weather_report_log` (1), assumed name | text, created_at, provider, fallback_level |
| `load_agent_calls` | `agent_call_log` (1) | created_at, agent, provider, model, latency_ms, status, fallback_level |
| `load_failed_calls` | `agent_failure_log` (1) | created_at, agent, provider, model, error, fallback_level |
| `load_drift_events` | `drift_log` (1) | created_at, kind, metric, statistic, threshold, action |
| `load_model_table` | Model Registry, newest version of `karachi_<target>` | target, model_name, model_version, family, rmse, mae, r2, baseline_rmse, baseline_mae, baseline_r2 |

`fallback_level` 0 means the first provider answered; above 0 means a fallback.

## What each page reads

| Page | Reads | With the Feature Store on 20 December 2026 |
|---|---|---|
| Start page | `karachi_observations` | real latest observation |
| Forecast | `forecast_ledger`, `karachi_observations` | empty, no ledger yet |
| Weather report | `weather_report_log` | empty |
| Agent activity | `alert_log`, `agent_call_log`, `agent_failure_log` | empty |
| EDA | `docs/eda/*.png`, `docs/eda_findings.md` | the fixed report, on any backend |
| Model performance | Model Registry | 8 registered champions |
| Explainability | Model Registry | the 8 models; no SHAP or LIME yet |
| Drift | `drift_log` | empty |

With `DASHBOARD_ALLOW_SAMPLE=1` the same day, every page except EDA showed
sample data, because there was no forecast ledger.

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
  higher, the same edges as `docs/eda_findings.md`. The five names were read on
  20 December 2026 from
  [Environment and Climate Change Canada](https://www.canada.ca/en/environment-climate-change/services/weather-health/uv-index-sun-safety.html).
  The [WHO question page](https://www.who.int/news-room/questions-and-answers/item/radiation-the-ultraviolet-(uv)-index)
  read the same day groups the index only as 0-2, 3-7 and 8 and above.
- Values are rounded to a whole number (halves up) before a category is chosen.
- **Rain wording** is this project's own choice. Below 0.1 mm in the hour: no
  rain expected (probability under 20%), small chance of rain (under 50%), rain
  possible. From 0.1 mm: light (under 2.5 mm), moderate (under 7.6 mm) or heavy;
  "chance of" when the probability is under 50%, otherwise "likely".
- **Stale data**: a warning appears when the newest observation is more than 3
  hours old, the same limit as `scripts/forecast_now.py`.

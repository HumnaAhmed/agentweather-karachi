# AgentWeather Karachi

Student project to prepare hourly weather and air-quality forecasts for
Karachi, Pakistan, using Open-Meteo as its single data source.

Weather data by [Open-Meteo.com](https://open-meteo.com/en/licence).

Air quality uses the US EPA AQI (`us_aqi`) as returned by Open-Meteo, from 0
to 500; values are not rescaled.

Data window: hourly weather and air-quality data were verified back to
10 December 2024 (two years; checked 10 December 2026). See
`docs/backfill_report.md`.

## Setup

From this folder in PowerShell:

```powershell
uv sync --group train
uv run --group train pytest
```

Project configuration and the target columns are in
`src/agentweather/config.py`. Hopsworks requires the environment variables
`HOPSWORKS_API_KEY` and `HOPSWORKS_PROJECT`; `HOPSWORKS_HOST` is an optional
override for a custom instance. Groq uses `GROQ_API_KEY`. Open-Meteo does not
need an API key for the public endpoint.

## Dashboard

Public dashboard: https://agentweather--karachi.streamlit.app (it shows data from a public snapshot; while the Hopsworks free-tier budget is used up it shows a "Degraded mode" banner).

A Streamlit dashboard shows the forecast, the weather report, agent activity,
EDA, model performance, explanations and drift. Weather data by
[Open-Meteo.com](https://open-meteo.com/) (CC BY 4.0).

To try it with sample data:

```powershell
uv sync --locked --group train --group app
$env:DASHBOARD_BACKEND = "sample"
uv run --group app streamlit run app/streamlit_app.py
```

See [docs/dashboard.md](docs/dashboard.md) for the other data sources and
[docs/deployment.md](docs/deployment.md) for hosting.

Fallbacks and limits: docs/fallbacks.md

## Live source check

Run `uv run python scripts/live_check.py` to make one Open-Meteo fetcher call.
It prints the row count and column names only.

## Scheduled workflows

| Workflow | File | Schedule (UTC) | What it does |
|---|---|---|---|
| Hourly ingestion | `.github/workflows/ingest.yml` | minutes 17 and 47 of every hour | Writes new hourly data to the Feature Store |
| Daily training | `.github/workflows/train.yml` | 02:23 and 14:23 | Trains models and registers better ones; see [docs/training.md](docs/training.md) |
| Agents | `.github/workflows/agents.yml` | every 3 hours at minute 7 | Forecast, alerts, weather report and drift; see [docs/agents.md](docs/agents.md) |
| Publish dashboard data | `.github/workflows/publish_dashboard_data.yml` | after a successful Hourly ingestion, Agents, Explanations or Daily training run, and by hand | Writes the public snapshot to the branch `dashboard-data` |
| Explanations | `.github/workflows/explain.yml` | manual only for now | Computes SHAP and LIME explanations of the champion models; see [docs/explainability.md](docs/explainability.md) |

Ingestion, training and agents can also be started manually.

## Hourly ingestion

It ingests Karachi hourly weather and air-quality data from the Open-Meteo
[Forecast API](https://open-meteo.com/en/docs) and
[Air Quality API](https://open-meteo.com/en/docs/air-quality-api). Hopsworks
uses the SaaS default host unless the optional `HOPSWORKS_HOST` override is
configured.
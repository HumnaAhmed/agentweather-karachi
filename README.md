# AgentWeather Karachi

Student project to prepare hourly weather and air-quality forecasts for
Karachi, Pakistan.

## Setup

From this folder in PowerShell:

```powershell
uv sync
uv run pytest
```

Project configuration and the target columns are in
`src/agentweather/config.py`. Secrets are loaded from environment variables;
`.env.example` lists their names without values.

## Live source check

Run `uv run python scripts/live_check.py` to make one fetcher call per source.
It prints row counts and column names only. OpenWeather and AQICN are skipped
if their environment variables are not set; Open-Meteo does not need a key.
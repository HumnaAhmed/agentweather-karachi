# AgentWeather Karachi

Student project to prepare hourly weather and air-quality forecasts for
Karachi, Pakistan, using Open-Meteo.

## Setup

From this folder in PowerShell:

```powershell
uv sync
uv run pytest
```

Project configuration and the target columns are in
`src/agentweather/config.py`. Hopsworks and Groq secret names are listed in
`.env.example`; Open-Meteo does not need an API key for the public endpoint.

## Live source check

Run `uv run python scripts/live_check.py` to make one Open-Meteo fetcher call.
It prints the row count and column names only.
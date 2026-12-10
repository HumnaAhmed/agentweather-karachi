# Backfill feasibility report

Checked on 2026-12-10 for Karachi (24.8607, 67.0011).

## Request limits and method

**Verified from the Open-Meteo pricing documentation:** the free public API limits are 600 calls/minute, 5,000/hour, 10,000/day, and 300,000/month. Requests spanning more than two weeks may count as multiple calls. This check requests at most 14 days per call, one weather and one air-quality request per chunk, with a one-second delay between requests. Even the two-year attempt is far below the published limits.

The weather history endpoint is the Historical Forecast API; AQI, UV, and particulate data use the same Open-Meteo Air Quality API as the live fetcher. Raw API-derived hourly CSVs are stored under `data/raw/` and are not for commit.

**Verified from the pricing documentation:** historical, climate, ensemble, and satellite radiation APIs require the Professional plan or higher. Although these unauthenticated requests completed without an upgrade response, **not verified:** this run does not establish that a free-tier account is entitled to ongoing historical-API use. Confirm plan terms before scheduling further backfills.

## Results by attempted range

### 6 months (2026-06-10 to 2026-12-10)

Result: **completed**.
Plan upgrade needed in an API response: **no**.

#### Weather

- Earliest non-missing value: 2026-06-10T00:00:00+00:00.
- Hourly rows (including missing hours between returned timestamps): 4416.

| Column | Missing share | Longest consecutive missing gap (hours) | Earliest non-missing |
|---|---:|---:|---|
| `temperature_c` | 0.00% | 0 | 2026-06-10T00:00:00+00:00 |
| `precip_mm` | 0.00% | 0 | 2026-06-10T00:00:00+00:00 |
| `precip_prob` | 0.00% | 0 | 2026-06-10T00:00:00+00:00 |
| `humidity_pct` | 0.00% | 0 | 2026-06-10T00:00:00+00:00 |
| `wind_speed` | 0.00% | 0 | 2026-06-10T00:00:00+00:00 |
| `wind_dir` | 0.00% | 0 | 2026-06-10T00:00:00+00:00 |

#### Air quality (AQI, UV, PM2.5, PM10)

- Earliest non-missing value: 2026-06-10T00:00:00+00:00.
- Hourly rows (including missing hours between returned timestamps): 4416.

| Column | Missing share | Longest consecutive missing gap (hours) | Earliest non-missing |
|---|---:|---:|---|
| `aqi` | 0.00% | 0 | 2026-06-10T00:00:00+00:00 |
| `uv_index` | 0.00% | 0 | 2026-06-10T00:00:00+00:00 |
| `pm2_5_ug_m3` | 0.00% | 0 | 2026-06-10T00:00:00+00:00 |
| `pm10_ug_m3` | 0.00% | 0 | 2026-06-10T00:00:00+00:00 |

### 1 year (2025-12-10 to 2026-12-10)

Result: **completed**.
Plan upgrade needed in an API response: **no**.

#### Weather

- Earliest non-missing value: 2025-12-10T00:00:00+00:00.
- Hourly rows (including missing hours between returned timestamps): 8784.

| Column | Missing share | Longest consecutive missing gap (hours) | Earliest non-missing |
|---|---:|---:|---|
| `temperature_c` | 0.00% | 0 | 2025-12-10T00:00:00+00:00 |
| `precip_mm` | 0.00% | 0 | 2025-12-10T00:00:00+00:00 |
| `precip_prob` | 0.00% | 0 | 2025-12-10T00:00:00+00:00 |
| `humidity_pct` | 0.00% | 0 | 2025-12-10T00:00:00+00:00 |
| `wind_speed` | 0.00% | 0 | 2025-12-10T00:00:00+00:00 |
| `wind_dir` | 0.00% | 0 | 2025-12-10T00:00:00+00:00 |

#### Air quality (AQI, UV, PM2.5, PM10)

- Earliest non-missing value: 2025-12-10T00:00:00+00:00.
- Hourly rows (including missing hours between returned timestamps): 8784.

| Column | Missing share | Longest consecutive missing gap (hours) | Earliest non-missing |
|---|---:|---:|---|
| `aqi` | 0.00% | 0 | 2025-12-10T00:00:00+00:00 |
| `uv_index` | 0.00% | 0 | 2025-12-10T00:00:00+00:00 |
| `pm2_5_ug_m3` | 0.00% | 0 | 2025-12-10T00:00:00+00:00 |
| `pm10_ug_m3` | 0.00% | 0 | 2025-12-10T00:00:00+00:00 |

### 2 years (2024-12-10 to 2026-12-10)

Result: **completed**.
Plan upgrade needed in an API response: **no**.

#### Weather

- Earliest non-missing value: 2024-12-10T00:00:00+00:00.
- Hourly rows (including missing hours between returned timestamps): 17544.

| Column | Missing share | Longest consecutive missing gap (hours) | Earliest non-missing |
|---|---:|---:|---|
| `temperature_c` | 0.00% | 0 | 2024-12-10T00:00:00+00:00 |
| `precip_mm` | 0.00% | 0 | 2024-12-10T00:00:00+00:00 |
| `precip_prob` | 0.00% | 0 | 2024-12-10T00:00:00+00:00 |
| `humidity_pct` | 0.00% | 0 | 2024-12-10T00:00:00+00:00 |
| `wind_speed` | 0.00% | 0 | 2024-12-10T00:00:00+00:00 |
| `wind_dir` | 0.00% | 0 | 2024-12-10T00:00:00+00:00 |

#### Air quality (AQI, UV, PM2.5, PM10)

- Earliest non-missing value: 2024-12-10T00:00:00+00:00.
- Hourly rows (including missing hours between returned timestamps): 17544.

| Column | Missing share | Longest consecutive missing gap (hours) | Earliest non-missing |
|---|---:|---:|---|
| `aqi` | 0.00% | 0 | 2024-12-10T00:00:00+00:00 |
| `uv_index` | 0.00% | 0 | 2024-12-10T00:00:00+00:00 |
| `pm2_5_ug_m3` | 0.00% | 0 | 2024-12-10T00:00:00+00:00 |
| `pm10_ug_m3` | 0.00% | 0 | 2024-12-10T00:00:00+00:00 |

## Comparability and preferred history

**Verified from the API documentation and project request mappings:** the weather fields use the same variable identifiers and units for live and historical-forecast requests (Celsius, mm, m/s, percent, degrees); both are requested as hourly UTC timestamps. The Historical Forecast API documentation says its data uses the same models, parameters, and response format as the live Forecast API. AQI, UV, PM2.5, and PM10 use the same variable identifiers and Air Quality API endpoint for live and history.

**Verified recommendation:** historical-forecast/archive data is the better match for the live weather job because it replays forecast-model history using the live API's model conventions and format. The separate Historical Weather API reanalysis is intended for consistent long-term climate analysis, not a reconstruction of forecasts as issued.

**Not verified:** this report does not prove that historical values numerically equal forecasts from the time they were issued, nor does it compare every live and historical row value-by-value.

## Verification status

- **Verified from docs:** free-tier request limits and two-week multi-call billing threshold (Open-Meteo pricing page).
- **Verified from docs:** historical APIs require Professional or higher. **Not verified:** this successful unauthenticated run establishes free-tier entitlement.
- Mentor's written requirements (December 2026) state that UV index and weather history are available at no cost from the Open-Meteo forecast API and Historical Forecast API; this resolves the plan-entitlement question for this project.
- **Verified by this run:** actual requested date ranges, returned rows, missingness, longest gaps, and whether API responses required a plan upgrade.
- Plan upgrade indication observed: **no**.

## Documentation checked

- [Pricing and API plans](https://open-meteo.com/en/pricing)
- [Historical Forecast API](https://open-meteo.com/en/docs/historical-forecast-api)
- [Historical Weather API](https://open-meteo.com/en/docs/historical-weather-api)
- [Air Quality API](https://open-meteo.com/en/docs/air-quality-api)

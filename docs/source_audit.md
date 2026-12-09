# Open-Meteo source note

Checked on 9 December 2026. **Verified from docs** means Open-Meteo's
documentation states the item. **Not verified** means the docs do not establish
it. A live API probe is labeled separately and is not a general availability
guarantee.

**Verified from docs:** Open-Meteo provides weather forecasts at
`api.open-meteo.com/v1/forecast` and air-quality data at
`air-quality-api.open-meteo.com/v1/air-quality`. The archive for weather
forecasts is `historical-forecast-api.open-meteo.com/v1/forecast`; the
air-quality endpoint accepts `start_date` and `end_date` for archived hourly
data.

## Target mapping

| Target | Live variable and endpoint | History variable and endpoint | Status |
|---|---|---|---|
| `aqi` | `us_aqi` from the Air Quality API | `us_aqi` from the Air Quality API with date parameters | **Verified from docs:** Hourly US AQI is offered. Open-Meteo documents the US scale as 0-500; keep its values unchanged. |
| `temperature_c` | `temperature_2m` from Weather Forecast API | `temperature_2m` from Historical Forecast API | **Verified from docs:** Hourly temperature can be requested in Celsius. |
| `precip_mm` | `precipitation` from Weather Forecast API | `precipitation` from Historical Forecast API | **Verified from docs:** Hourly precipitation is reported in mm as the preceding-hour amount. |
| `precip_prob` | `precipitation_probability` from Weather Forecast API | `precipitation_probability` from Historical Forecast API | **Verified from docs:** Hourly precipitation probability is available. |
| `humidity_pct` | `relative_humidity_2m` from Weather Forecast API | `relative_humidity_2m` from Historical Forecast API | **Verified from docs:** Hourly relative humidity is available. |
| `uv_index` | `uv_index` from Air Quality API | `uv_index` from Air Quality API with date parameters | **Verified from docs:** Hourly UV index is available from the air-quality endpoint. |
| `wind_speed` | `wind_speed_10m` from Weather Forecast API | `wind_speed_10m` from Historical Forecast API | **Verified from docs:** Hourly 10 m wind speed is available; request metres per second. |
| `wind_dir` | `wind_direction_10m` from Weather Forecast API | `wind_direction_10m` from Historical Forecast API | **Verified from docs:** Hourly 10 m wind direction is available in degrees. |
| Supporting data | `pm2_5_ug_m3` and `pm10_ug_m3` from Air Quality API | Same variables from Air Quality API with date parameters | **Verified from docs:** Both particulate-matter variables are available hourly in micrograms per cubic metre. |

**Verified from docs:** Weather requests can use UTC timestamps, Celsius,
millimetres, and metres per second. The historical forecast archive uses the same models
and parameters as the live Weather Forecast API and has global coverage, with
individual model archives beginning in 2021 or 2022. The archive is forecast
history, not station-observed weather.

## Coverage, limits, and terms

- **Verified from docs:** The Air Quality API uses CAMS Europe and global
  models. Its listed global datasets are about 45 km and 11 km resolution,
  have three-hourly underlying resolution, and begin in August 2022 and
  November 2024 respectively. Hourly API output should not be read as
  independent hourly measurements.
- **Not verified:** The API documentation does not promise station-level
  accuracy for Karachi. A no-key API probe at the Karachi coordinates returned
  48 historical hourly rows for 8-9 December 2025 from both endpoints; all
  48 `us_aqi` values in that response were non-null. This is one sampled
  interval, not a check of the full archive.
- **Verified from docs:** The public API requires no key and is for
  non-commercial use. Its published limits are 600 calls/minute, 5,000/hour,
  10,000/day, and 300,000/month, with no uptime guarantee.
- **Verified from docs:** The pricing page says historical APIs require the
  Professional plan or higher.
- **Not verified:** Whether that restriction also applies to the public
  no-key endpoints, and the maximum free historical date range, are unclear.
  The sampled no-key history calls succeeded. Confirm account terms before a
  full backfill.
- **Verified from docs:** API data is offered under CC BY 4.0; give appropriate
  attribution and indicate modifications. Add an Open-Meteo credit anywhere
  the data is displayed.
- **Not verified:** A continuous one-to-two-year Karachi AQI/UV history has
  not been checked. The documented global air-quality archive starts in 2022,
  and weather forecast archives start around 2021/2022, so the intended
  period is within the stated archive dates.

## AQI scale

**Verified from docs:** Use Open-Meteo's `us_aqi` variable, not
`european_aqi`. The documentation describes the US AQI range as 0-500.
Although the project brief calls this 1-500, the API's 0 value is valid and
will be stored without an artificial offset.

## Substitutions

OpenWeather and AQICN were replaced with Open-Meteo on the mentor's direction
that those sources are paid. **Not verified:** Their current account pricing
was not independently audited for this source note. No second provider is
used by the project.

## Documentation checked

- [Weather Forecast API](https://open-meteo.com/en/docs)
- [Air Quality API](https://open-meteo.com/en/docs/air-quality-api)
- [Historical Forecast API](https://open-meteo.com/en/docs/historical-forecast-api)
- [Model updates and data availability](https://open-meteo.com/en/docs/model-updates)
- [Pricing and free-tier limits](https://open-meteo.com/en/pricing)
- [Data licence](https://open-meteo.com/en/licence)

# Weather and air-quality source audit

Checked on 9 December 2026. “Verified from docs” means the linked provider
documentation explicitly describes the item. “Not verified” means the
documentation did not establish it; it is not an assumption that the field is
unavailable.

The shared schema will use `timestamp_utc` and these eight columns:
`aqi` (US EPA scale, 0-500), `temperature_c` (C), `precip_mm` (mm per hour),
`precip_prob` (percent), `humidity_pct` (percent), `uv_index` (index),
`wind_speed` (m/s), and `wind_dir` (meteorological degrees).

## Field coverage

| Target | OpenWeather | AQICN / WAQI | Open-Meteo |
|---|---|---|---|
| `aqi` | **Verified from docs:** Air Pollution API gives current and forecast AQI hourly, but its native index is 1-5, not US EPA or European AQI. Historical data is documented from 27 Nov 2020; free-plan access to the history endpoint is **not verified**. | **Verified from docs:** JSON API provides current AQI and 3-8 day air-quality forecasts. The scale page identifies its AQI scale as US-EPA 2016. Hourly forecast resolution is **not verified**. | **Verified from docs:** Air Quality API offers hourly `us_aqi` and `european_aqi` variables. Its `past_days` parameter is documented, but free-tier access to historical AQI is **not verified**. |
| `temperature_c` | **Verified from docs:** The free 5-day forecast has temperature every 3 hours; One Call v4 has hourly data. Historical weather is offered through a student plan or One Call, not established for the standard free plan. | **Verified from official demo response:** A current temperature reading appears as `data.iaqi.t.v`. Its unit, availability for Karachi, and forecast/history coverage are **not verified**. | **Verified from docs:** Hourly 2 m temperature is available in Celsius. Historical reanalysis goes back to 1940, but the historical API is not free. |
| `precip_mm` | **Verified from docs:** The free forecast reports rain volume for a 3-hour period. One Call has hourly rain in mm when present. These are different accumulation periods. | **Not verified:** Exact precipitation fields and units were not confirmed in the readable API documentation or the demo response. | **Verified from docs:** Hourly precipitation is in mm and is the preceding-hour sum; the historical weather API has precipitation. Historical API access is not free. |
| `precip_prob` | **Verified from docs:** The free 3-hour forecast and One Call expose probability of precipitation as a 0-1 fraction. Convert to percent. | **Not verified:** A precipitation-probability field was not documented in the readable API documentation. | **Verified from docs:** The weather forecast API has hourly precipitation probability. Its historical reanalysis does not document this target; archived forecasts are a separate product. |
| `humidity_pct` | **Verified from docs:** Humidity is available in the free 3-hour forecast and One Call hourly data. | **Verified from official demo response:** A current humidity reading appears as `data.iaqi.h.v`; city coverage and forecast/history availability are **not verified**. | **Verified from docs:** Hourly relative humidity is available; historical weather includes hourly humidity. |
| `uv_index` | **Verified from docs:** Not listed in the standard free 5-day forecast fields. One Call provides hourly UV index. | **Verified from official demo response:** A daily forecast contains `data.forecast.daily.uvi`. Hourly UV, units, and Karachi availability are **not verified**. | **Verified from docs:** The Air Quality API offers hourly UV index. Global source datasets include 3-hourly data, so hourly output should not be mistaken for an independently observed hourly measurement. Free historical UV access is **not verified**. |
| `wind_speed` | **Verified from docs:** Free forecast and One Call include wind speed in m/s when requested with metric units; the free forecast is every 3 hours. | **Verified from official demo response:** A current wind reading appears as `data.iaqi.w.v`; its unit, city coverage, and forecast/history availability are **not verified**. | **Verified from docs:** Hourly 10 m wind speed is available; request `wind_speed_unit=ms` to get m/s. Historical weather includes hourly wind speed. |
| `wind_dir` | **Verified from docs:** Free forecast and One Call include meteorological wind direction in degrees; free forecast is every 3 hours. | **Not verified:** The API overview does not specify a wind-direction field. | **Verified from docs:** Hourly 10 m wind direction is available. Historical weather includes hourly wind direction. |

## Access, history, and limits

| Source | Live / forecast | Historical coverage | Free allowance / rate limit |
|---|---|---|---|
| OpenWeather standard API key | **Verified from docs:** Current weather, 5-day / 3-hour forecast, and Air Pollution API. One Call v4 adds hourly data and up to 48 hours of hourly forecast, but requires its separate subscription. | **Verified from docs:** Air Pollution history starts 27 Nov 2020. Standard free weather access does not list historical weather; eligible students have a separate free history plan. One Call advertises historical hourly weather since 1979. Whether every history endpoint is included in each free account is **not verified**. | **Verified from docs:** Standard free plan: 60 calls/minute and 1,000,000 calls/month. One Call: first 1,000 calls/day free; additional calls cost money. A payment method is required and the default daily limit is 2,000, so set it to 1,000 to avoid charges. |
| AQICN / WAQI | **Verified from docs:** Token-based JSON API provides current AQI and a 3-8 day air-quality forecast. Forecast time resolution is **not verified**. | **Verified from docs:** Historical data is handled through a separate data platform; availability for this student project is **not verified**. The public API terms prohibit redistribution as cached or archived data. | **Verified from docs:** API is described as free, requires a valid token, and has a default quota of 1,000 requests/second, subject to quota. A token-specific quota is **not verified**. API use is non-commercial, attribution is required, and cached/archived data cannot be redistributed. |
| Open-Meteo | **Verified from docs:** No key is required for the free, non-commercial API. Weather forecasts default to 7 days (up to 16); Air Quality forecasts default to 5 days (up to 7). | **Verified from docs:** Weather reanalysis extends to 1940 and historical forecast archives start around 2021/2022. The pricing page says historical APIs require the Professional plan or higher. Air Quality lists `past_days` up to 92, but its free-tier eligibility is **not verified**. | **Verified from docs:** Free tier is non-commercial, no uptime guarantee, and limits are 600 calls/minute, 5,000/hour, 10,000/day, and 300,000/month. Attribution is required under CC BY 4.0. |

## AQI scale and recommendation

- **Verified from docs:** OpenWeather's native Air Pollution AQI is its own
  1-5 scale (Good through Very Poor), not a US EPA or European AQI. Its
  pollutant concentrations can be used to calculate another scale, but that
  calculation is not part of this source audit.
- **Verified from docs:** AQICN describes its scale as US-EPA 2016.
- **Verified from docs:** Open-Meteo provides both US AQI and European AQI.
- **Recommendation:** Use US EPA AQI for the shared `aqi` target. AQICN and
  Open-Meteo document that scale directly; do not merge OpenWeather's 1-5 value
  into it. If OpenWeather AQI is needed later, calculate US EPA AQI from its
  pollutant concentrations with a separately tested conversion.

## Source recommendation and substitutions

- Use Open-Meteo as the primary hourly forecast feed: its free weather and air
  quality endpoints jointly expose the required columns, while OpenWeather's
  standard free forecast is only every 3 hours and does not list UV. One Call
  is a possible alternative, but requires a separate subscription and a strict
  daily cap.
- Use Open-Meteo `us_aqi` for the persisted hourly AQI forecast. Keep AQICN
  for live comparison only unless its terms and project storage use are
  explicitly approved; the API terms prohibit cached or archived redistribution.
- These are planned substitutions for OpenWeather's standard forecast and
  AQICN's AQI data, not evidence that a specific Karachi response has been
  tested. The AQICN API's detailed schema did not load in the documentation
  reader; its official demo response confirmed the current `aqi` and timestamp
  shape, but the demo token returned a fixed Shanghai feed even for a Karachi
  coordinate request. A real Karachi feed and Open-Meteo grid coverage have not
  been tested.

## Documentation checked

- [OpenWeather free and One Call pricing](https://openweathermap.org/price)
- [OpenWeather One Call v4](https://openweathermap.org/api/one-call-4)
- [OpenWeather 5-day / 3-hour forecast](https://openweathermap.org/api/forecast5)
- [OpenWeather Air Pollution API](https://openweathermap.org/api/air-pollution)
- [OpenWeather One Call FAQ](https://openweathermap.org/faq#onecall)
- [AQICN API and terms](https://aqicn.org/api/)
- [AQICN API documentation](https://aqicn.org/json-api/doc/) (the page returned “Loading...”)
- [AQICN official demo feed](https://api.waqi.info/feed/shanghai/?token=demo) (checked for response shape only; its sample data was not saved)
- [AQICN US-EPA 2016 scale](https://aqicn.org/scale/)
- [AQICN historical data platform](https://aqicn.org/data-platform/)
- [Open-Meteo Weather Forecast API](https://open-meteo.com/en/docs)
- [Open-Meteo Air Quality API](https://open-meteo.com/en/docs/air-quality-api)
- [Open-Meteo Historical Weather API](https://open-meteo.com/en/docs/historical-weather-api)
- [Open-Meteo Historical Forecast API](https://open-meteo.com/en/docs/historical-forecast-api)
- [Open-Meteo pricing and free-tier limits](https://open-meteo.com/en/pricing)
- [Open-Meteo data licence](https://open-meteo.com/en/licence)

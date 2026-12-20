# Alert rules

`agentweather.alerts.evaluate` takes a 24 hour forecast (`target_time_utc`,
`metric`, `value`) and returns rows for `alert_log`. Each rule raises at most
one alert, at the highest level reached; its hours run from the first to the
last hour at or above that level's limit, and may include quieter hours between.

**Every threshold below is proposed, to be confirmed by Humna.**

## Thresholds

| Rule | Unit | info | warning | severe | Basis | Status |
|---|---|---:|---:|---:|---|---|
| Air quality | US AQI | 101 | 151 | 201 | US EPA band starts | proposed, to be confirmed by Humna |
| UV | index | 6 | 8 | 11 | High, Very High, Extreme | proposed, to be confirmed by Humna |
| Heat | C, at or above | 34.6 | 35.7 | 37.3 | p90, p95, p99 of daily maxima | proposed, to be confirmed by Humna |
| Cold | C, at or below | 15.2 | 14.5 | 12.6 | p10, p5, p1 of daily minima | proposed, to be confirmed by Humna |
| Strong wind | m/s | 5.5 | 5.9 | 6.5 | p90, p95, p99 of daily maxima | proposed, to be confirmed by Humna |
| Heavy rain | mm in one hour | 1.0 | 7.0 | 15.0 | p95, p99, p99.9 of wet hours | proposed, to be confirmed by Humna |
| Heavy rain, also needed | probability, % | 64 | 64 | 64 | p25 of hours with 1 mm or more | proposed, to be confirmed by Humna |

Wind speed is in metres per second (`wind_speed_unit=ms` in
`sources/open_meteo.py`). AQI and UV values are rounded to a whole number first.

## Sources

- AQI bands: [AirNow, AQI basics](https://www.airnow.gov/aqi/aqi-basics/), read
  20 December 2026: Good 0-50, Moderate 51-100, Unhealthy for Sensitive Groups
  101-150, Unhealthy 151-200, Very Unhealthy 201-300, Hazardous 301 and higher.
- UV categories: the ones the dashboard uses (`eda.UV_CATEGORIES`); see
  `docs/dashboard.md`.
- Everything else: `python scripts/alert_thresholds.py` on 17,624 hourly rows,
  10 December 2024 to 14 December 2026 (local copy of `karachi_features`), 733
  complete local days and 1,255 wet hours. The data is Open-Meteo model output,
  not station measurements.

```
Daily maximum temperature (C): p90=34.58, p95=35.70, p99=37.34
Daily minimum temperature (C): p10=15.22, p5=14.46, p1=12.63
Daily maximum wind speed (m/s): p90=5.52, p95=5.94, p99=6.49
Rain in a wet hour (mm): p95=1.00, p99=6.95, p99.9=15.04
Rain probability in a wet hour (%): p25=0.00, p50=5.00, p75=29.00
Rain probability when 1 mm or more fell (%): p25=64.00, p50=85.50, p75=98.00
```

## Limits of these rules

- Percentiles describe how unusual a value is in Karachi, not how harmful it is.
- The rain probability limit comes from values for the hour itself. A forecast
  made 24 hours ahead is likely to score lower, so rain alerts may rarely fire.
  A limit of 30% would have kept 57 of the 64 past hours with 1 mm or more.
- A smooth forecast tends to miss peaks, so limits near the p99 may be reached
  less often than the history suggests. This was not measured.

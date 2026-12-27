# Alert rules

`agentweather.alerts.evaluate` takes a 24 hour forecast (`target_time_utc`,
`metric`, `value`) and returns rows for `alert_log`. Each rule raises at most
one alert, at the highest level reached; its hours run from the first to the
last hour at or above that level's limit, and may include quieter hours between.

**Every threshold below is confirmed by Humna on 27 December 2026.**

## Thresholds

| Rule | Unit | info | warning | severe | Basis | Status |
|---|---|---:|---:|---:|---|---|
| Air quality | US AQI | 101 | 151 | 201 | US EPA band starts | confirmed by Humna on 27 December 2026 |
| UV | index | 6 | 8 | 11 | High, Very High, Extreme | confirmed by Humna on 27 December 2026 |
| Heat | C, at or above | 34.6 | 35.7 | 37.3 | p90, p95, p99 of daily maxima | confirmed by Humna on 27 December 2026 |
| Cold | C, at or below | 15.2 | 14.5 | 12.6 | p10, p5, p1 of daily minima | confirmed by Humna on 27 December 2026 |
| Strong wind | m/s | 5.5 | 5.9 | 6.5 | p90, p95, p99 of daily maxima | confirmed by Humna on 27 December 2026 |
| Heavy rain | mm in one hour | 1.0 | 7.0 | 15.0 | p95, p99, p99.9 of wet hours | confirmed by Humna on 27 December 2026 |
| Heavy rain, also needed | probability, % | 64 | 64 | 64 | p25 of hours with 1 mm or more | confirmed by Humna on 27 December 2026 |

Wind speed is in metres per second (`wind_speed_unit=ms` in
`sources/open_meteo.py`). AQI and UV values are rounded to a whole number first.

## Who an alert speaks to

Rules decide the hazard; a model only words it. `message_text` holds three lines:

```
Public: ...
Sensitive groups: ...
Outdoor workers: ...
```

- With a model: one call words all alerts of a run. The answer is rejected, and
  the template used for every alert, if a label is missing, a line does not end
  as a sentence, or a number appears that is not in that alert's reason and hours.
  A rejection writes `WordingMismatch` to `agent_failure_log`. The checks do not
  judge whether the advice itself is sound.
- Without a model: the public line holds the level, reason and hours, then fixed
  advice; the other two lines are fixed advice. The sentences are in `ADVICE` in
  `src/agentweather/alerts.py`, one set per rule and level. They are general care
  written for this project, **confirmed by Humna on 27 December 2026**, not medical
  advice from a health authority.
- Alerts recorded before this change have one line.
- The model call is limited to 1024 tokens, reasoning included, so a run with
  many alerts may be cut off and fall back to the template. Not measured.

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

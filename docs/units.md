# Units

Forecasts, targets and error values (RMSE, MAE) use these units.

| Metric | Unit | How it is set | Code |
|---|---|---|---|
| `temperature_c` | degrees Celsius (°C) | requested: `temperature_unit=celsius` | `src/agentweather/sources/open_meteo.py` lines 24, 100 |
| `precip_mm` | millimetres (mm), hourly value | requested: `precipitation_unit=mm` | `src/agentweather/sources/open_meteo.py` lines 25, 101 |
| `precip_prob` | percent (%) | no parameter; API default | `src/agentweather/sources/open_meteo.py` lines 26 |
| `humidity_pct` | percent (%), relative humidity | no parameter; API default | `src/agentweather/sources/open_meteo.py` lines 27 |
| `wind_speed` | metres per second (m/s), at 10 m | requested: `wind_speed_unit=ms` | `src/agentweather/sources/open_meteo.py` lines 28, 102 |
| `wind_dir` | degrees (0 to 360), at 10 m | no parameter; API default | `src/agentweather/sources/open_meteo.py` lines 29 |
| `aqi` | US AQI index (`us_aqi`) | chosen by the field name | `src/agentweather/sources/open_meteo.py` lines 32 |
| `uv_index` | UV index (no unit) | chosen by the field name | `src/agentweather/sources/open_meteo.py` lines 33 |
| pm2_5_ug_m3, pm10_ug_m3 (model inputs) | µg/m³ | no parameter; API default | `src/agentweather/sources/open_meteo.py` lines 34, 35 |

Checked on 20 December 2026:

- The `hourly_units` field of a live API response reported the same units.
- Stored wind speeds for 10 December 2024 and 10 June 2026 are identical to a
  fresh request in m/s, so the backfilled history is in m/s too.

Wind speed is in m/s, not km/h. Multiply by 3.6 to show km/h.

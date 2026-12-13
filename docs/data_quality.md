# Data quality report

- Rows before imputation: 17544.
- Rows after imputation: 17544.
- UTC date range: 2024-12-10T00:00:00+00:00 to 2026-12-10T23:00:00+00:00.
- Rows with at least one remaining missing value: 0.

| Column | Missing before | Missing after | Imputed values |
|---|---:|---:|---:|
| `temperature_c` | 0.00% | 0.00% | 0 |
| `precip_mm` | 0.00% | 0.00% | 0 |
| `precip_prob` | 0.00% | 0.00% | 0 |
| `humidity_pct` | 0.00% | 0.00% | 0 |
| `wind_speed` | 0.00% | 0.00% | 0 |
| `wind_dir` | 0.00% | 0.00% | 0 |
| `aqi` | 0.00% | 0.00% | 0 |
| `uv_index` | 0.00% | 0.00% | 0 |
| `pm2_5_ug_m3` | 0.00% | 0.00% | 0 |
| `pm10_ug_m3` | 0.00% | 0.00% | 0 |
| `wind_dir_sin` | N/A | 0.00% | 0 |
| `wind_dir_cos` | N/A | 0.00% | 0 |

## Feature store continuity

`python scripts/check_continuity.py` reads both version-2 groups and reports
the time range, missing hours, duplicates, empty or stale targets, and the
forecast flags of the newest 24 rows. A target is "stale" when it differs from
the value stored 24 hours later; wind directions are compared on the circle.

Before the fix (13 December 2026):

```
karachi_observations v2: rows=17593
  first=2024-12-10 00:00 last=2026-12-13 17:00 (UTC)
  duplicate_timestamps=0
  missing_hours=17 in 1 gap(s)
    2026-12-11 00:00 to 2026-12-11 16:00 (17 h)
karachi_features v2: rows=17593
  first=2024-12-10 00:00 last=2026-12-13 17:00 (UTC)
  duplicate_timestamps=0
  missing_hours=17 in 1 gap(s)
    2026-12-11 00:00 to 2026-12-11 16:00 (17 h)
  rows at least 24 h old with an empty target: 24 (2026-12-10 00:00 to 2026-12-10 23:00)
  rows whose target differs from the value 24 h later: 0
  rows at least 24 h old still flagged is_forecast_row: 24
  newest 24 h: rows=24, with a target=0, not flagged is_forecast_row=0
```

`python scripts/backfill_gap.py 2026-12-09` then fetched the live Open-Meteo
endpoints and rewrote every hour from 9 December 00:00 UTC through the same
alignment, imputation, feature and upsert code as the hourly run. It started a
day before the first empty target because stored 10 December values differed
from the current source (for example AQI by up to 3 and temperature by up to
0.7 C), while 9 December matched exactly. No values were imputed.

After the fix:

```
karachi_observations v2: rows=17610
  first=2024-12-10 00:00 last=2026-12-13 17:00 (UTC)
  duplicate_timestamps=0
  missing_hours=0 in 0 gap(s)
karachi_features v2: rows=17610
  first=2024-12-10 00:00 last=2026-12-13 17:00 (UTC)
  duplicate_timestamps=0
  missing_hours=0 in 0 gap(s)
  rows at least 24 h old with an empty target: 0
  rows whose target differs from the value 24 h later: 0
  rows at least 24 h old still flagged is_forecast_row: 0
  newest 24 h: rows=24, with a target=0, not flagged is_forecast_row=0
```

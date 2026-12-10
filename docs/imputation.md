# Imputation strategy

`impute_missing` works on a copy of an aligned frame. It adds a boolean
`<column>_imputed` indicator for every data column. Indicators are true only
where an originally missing value was filled. Any remaining missing rows are
counted in the log; long gaps are left unchanged.

The requested defaults are unchanged:

| Column(s) | Strategy |
|---|---|
| `temperature_c`, `humidity_pct`, `wind_speed` | Linear interpolation only for bounded gaps of 1-3 hours. Longer gaps stay missing. |
| `wind_dir` | Convert degrees to `wind_dir_sin` and `wind_dir_cos`, interpolate each component only for gaps up to 3 hours, then reconstruct degrees with `atan2`. The raw angle is never interpolated. |
| `aqi`, `pm2_5_ug_m3`, `pm10_ug_m3` | Linear interpolation only for bounded gaps of 1-6 hours. Longer gaps stay missing. |
| `precip_mm` | Never interpolate. Fill a gap of at most 3 hours with zero only when the immediately surrounding values are both zero. |
| `precip_prob` | Linear interpolation only for bounded gaps of 1-3 hours. |
| `uv_index` | Set missing values to zero at night; otherwise linearly interpolate bounded gaps of at most 3 hours. |

Night is determined by calculating solar elevation from each UTC timestamp and
the configured Karachi coordinates. Elevation at or below zero degrees is
treated as night. Sunrise/sunset are not included in the fetched hourly frame,
so no imputation defaults were changed to rely on unavailable columns.

Only fully bounded gaps within the stated limit are filled; interpolation
never fills the first or last rows or partially fills a longer gap.

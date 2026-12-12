# Naive 24-hour baseline

The baseline predicts each target using its value 24 hours earlier. The
17,544-row aligned and imputed dataset is split chronologically: the first
80% (rows 0-14,034) precedes validation, and the final 20% (rows 14,035-17,543)
is validation. Forecast rows without a known 24-hour-ahead target are excluded
from metrics, leaving 3,485 validation observations per target.

RMSE and MAE are calculated in each target's native units. Wind-direction
errors use the signed shortest circular difference in degrees. Its R2 uses
the sum of squared circular residuals relative to the validation set's
circular mean direction.

| Target | Validation rows | RMSE | MAE | R2 |
|---|---:|---:|---:|---:|
| `aqi` | 3,485 | 18.4202 | 12.4887 | 0.1104 |
| `temperature_c` | 3,485 | 1.2487 | 0.8839 | 0.8417 |
| `precip_mm` | 3,485 | 0.0749 | 0.0187 | -0.7635 |
| `precip_prob` | 3,485 | 8.8375 | 2.6732 | -0.6621 |
| `humidity_pct` | 3,485 | 14.2318 | 8.7742 | 0.5059 |
| `uv_index` | 3,485 | 0.7355 | 0.2708 | 0.8927 |
| `wind_speed` | 3,485 | 1.0692 | 0.8450 | 0.1363 |
| `wind_dir` | 3,485 | 41.7915 | 27.7564 | 0.4958 |

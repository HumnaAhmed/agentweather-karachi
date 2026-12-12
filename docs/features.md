# Features and 24-hour targets

`build_features` in `src/agentweather/features.py` takes an aligned,
imputed hourly frame with all eight configured target columns and UTC
timestamps. Timestamps must be unique, increasing, and exactly one hour apart.
It returns a copy and keeps the original values and any imputation indicators.

The generated time features are `hour`, `day`, `month`, `day_of_week`,
`hour_sin`, and `hour_cos`. Existing `wind_dir_sin` and `wind_dir_cos` columns
are preserved; if they are absent, they are computed from `wind_dir`.

For each target-related value, the builder adds signed differences over one
and three previous hourly steps, trailing rolling means and sample standard
deviations over windows of 3, 6, and 24 rows, and a 24-hour lag. Wind direction
differences use the shortest signed angular difference. A trailing window at
time *t* contains the current value and only earlier values, never later ones.
Each rolling window requires a complete window; early rows without enough
history remain NaN. Differences and lags likewise remain NaN until their
required earlier values exist.

For each target, `target_<name>` is the source column shifted 24 hourly rows
back relative to the feature timestamp, i.e. the value at *t + 24 hours*.
`is_forecast_row` is true exactly when the 24-hour-ahead timestamp lies beyond
the end of the supplied frame. The final 24 rows are retained with missing
targets and marked true; when a frame is shorter than 24 rows, all rows are
forecast rows. Missing values elsewhere remain missing rather than being
silently treated as forecast rows.

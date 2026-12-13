# Hopsworks feature-store schema

The project writes two version-2 offline feature groups in Hudi format, using
Hopsworks' Python streaming-write API. Both use `ts_epoch` (bigint, UTC epoch
seconds of `timestamp_utc`) as the primary key, event-time column, and Hudi
precombine key. `timestamp_utc` is an ordinary timestamp column, and every row
has `city="Karachi"`. Inserts use Hopsworks' `upsert` operation so
reprocessing an hour replaces its row rather than adding a duplicate.

`store.to_stored_schema` derives `ts_epoch` and casts every outgoing frame to
the group's stored column types and order before an insert. `wind_dir` is
stored as bigint, so interpolated directions are rounded to whole degrees.

Version 1 of both groups is keyed on `timestamp_utc`. It is kept unchanged and
is no longer written: any upsert that had to merge an existing row failed with
a `ClassCastException` on the timestamp ordering field (see
`docs/pipeline_log.md`).
Hopsworks documents that an existing row with the same primary key is updated
on offline writes. See the [Feature Group creation guide](https://docs.hopsworks.ai/latest/user_guides/fs/feature_group/create/).

| Group | Contents |
|---|---|
| `karachi_observations` | Aligned and imputed source values, wind-direction sine/cosine values, and boolean `<column>_imputed` indicators. |
| `karachi_features` | All original observation columns and imputation indicators, calendar/time features, differences, trailing rolling statistics, 24-hour lags, all eight `target_<name>` columns, and `is_forecast_row`. |

Both groups are created with online storage disabled; the current pipeline
uses the offline feature store. Missing target values in the final 24 rows
are retained and correspond to `is_forecast_row=True`.

The two-year backfill upload reads `data/raw/karachi_weather_2_years.csv` and
`data/raw/karachi_air_quality_2_years.csv`, combines their timestamp-aligned
fields, then applies `align_hourly`, `impute_missing`, and `build_features`.
The uploader reads both groups back and verifies row counts, timestamp
uniqueness, and representative rows against the prepared frames.

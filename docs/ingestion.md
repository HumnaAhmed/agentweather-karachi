# Hourly ingestion

Run the pipeline with `python -m agentweather.ingest`. It reads
`HOPSWORKS_API_KEY`, `HOPSWORKS_PROJECT` and, optionally, `HOPSWORKS_HOST`
(port 443); the hourly workflow passes all three from repository secrets. It requests three past
days and one forecast hour from Open-Meteo's live weather and air-quality
endpoints, aligns all rows to UTC hours, and discards future forecast
timestamps. The latest 72 past hours are imputed using
`docs/imputation.md`, then features and 24-hour targets are built.

The pipeline upserts the latest 48 hours into both feature groups. This
includes 24 hours whose 24-hour-ahead targets are now known and the newest
24 forecast rows, whose targets remain missing. Feature construction uses
the preceding 24 hours as warm-up history.

Source requests are attempted twice. The run fails with a non-zero status if
it cannot obtain 72 hours of complete required target values after imputation,
or if required rolling/lag features remain incomplete. It does not write
half-empty rows. Successful runs log the rows written per group, imputed
values in the batch, and elapsed seconds. Both version-2 groups use the same
`ts_epoch` key and `upsert`, so repeated runs replace existing hours. See
`docs/feature_store.md` for the schema.

Each run writes only the latest 48 hours. If runs are missed for longer than
that, the hours in between are not filled automatically. Find them with
`python scripts/check_continuity.py` and rewrite from a UTC date with
`python scripts/backfill_gap.py YYYY-MM-DD`.

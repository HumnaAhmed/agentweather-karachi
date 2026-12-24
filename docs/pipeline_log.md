# Pipeline log

## Stage 0 - project setup

- Created the `src/agentweather` package, Karachi configuration, target columns,
  environment-variable helper, pytest test, and GitHub Actions test workflow.
- Added `.env.example`, README setup steps, and `.gitignore` before any `.env`
  file existed. This establishes a safe, testable starting point.
- `uv` was missing, so it was installed with `py -m pip install --user uv`.
  The first `uv init` option was unsupported; using `--vcs none` completed
  initialization without reinitializing the existing Git repository.

## Step A1 - Python version

- Pinned the project to Python 3.12 because TensorFlow's install guide lists
  3.9-3.12. Prophet and Hopsworks PyPI metadata include Python 3.14, but using
  the TensorFlow guide's narrower supported range avoids its compatibility risk.
- The TensorFlow PyPI classifiers include 3.14 while its install guide does
  not; used the install guide as the conservative constraint.

## Step A2 - CI workflow

- Reviewed and kept the existing workflow: it syncs dependencies with uv and
  runs pytest on pushes and pull requests. No edit was needed.

## Step B - source audit

- Compared the three providers' field coverage, forecast/history availability,
  quotas, and AQI scales using their official documentation. Marked claims that
  the docs did not establish as unverified, and recommended Open-Meteo for the
  hourly forecast columns and US AQI.
- AQICN's detailed JSON docs returned only “Loading...”; recorded that schema
  limitation and its restriction on cached/archived data rather than assuming
  field coverage. Updated the config and test to use the requested column names.

## Step C1 - OpenWeather fetcher

- Added the OpenWeather forecast fetcher and shared HTTP/frame helpers, plus
  `requests` and `pandas`. Requests have timeouts, one short retry, and logged
  failures return an empty frame instead of raising into the run.
- Tests use a synthetic saved response. The free 3-hour forecast cannot safely
  fill hourly precipitation, probability, UV, or the shared US-AQI field, so
  those cells remain missing rather than being converted or invented.
- The timeout test confirmed one retry; all seven tests passed.

## Step C2 - AQICN fetcher

- Added a current AQI snapshot fetcher with the shared timeout/retry handling
  and a synthetic fixture. It floors the provider timestamp to a UTC hour and
  leaves other columns empty because their units or availability are unclear.
- The official demo response supplied the expected AQI/time shape but returned
  a fixed Shanghai feed for a Karachi-coordinate query. No live Karachi data
  was saved or used in tests; the response data is restricted from archiving.

## Step C3 - Open-Meteo fetcher and live check

- Added the Open-Meteo weather and air-quality fetcher, combined on hourly UTC
  timestamps, plus a script that reports only row counts and column names.
  Separate endpoints preserve the usable half if either request fails.
- Tests use synthetic saved fixtures, not live API calls. The first test run
  exposed an import-path issue in the script test; loading the script by file
  path fixed it. A later assertion was corrected to expect the shared empty
  frame's column names. The final suite passed all 15 tests.

## Source pivot - Open-Meteo only

- Replaced the earlier multi-provider plan with Open-Meteo only, as directed
  by the mentor. OpenWeather and AQICN were removed because they are paid for
  this project; no second source is being added.
- Official documentation confirms the requested live weather fields, US AQI,
  UV index, global CAMS coverage, attribution terms, and published free-tier
  request limits. A no-key Karachi request for 8-9 December 2025 returned 48
  hourly records from each history endpoint; all 48 AQI values were non-null.
- The pricing page says historical APIs require the Professional plan, while
  the sampled public historical endpoints accepted no-key requests. Whether
  the full long-range history is entitled under the free tier is unclear, so
  the source note records it as unverified.

## Step C - Open-Meteo fetcher

- Extended the single Open-Meteo fetcher to request 24 live hours or a supplied
  historical date range. History is requested in 14-day chunks, using the
  historical forecast endpoint for weather and the air-quality endpoint for
  US AQI, UV, and PM2.5/PM10 supporting measurements.
- Kept a consistent UTC timestamp, eight targets, and two pollutant support
  columns. Timeouts, short retries, HTTP/API errors, and partial source
  failures are handled without aborting the combined fetch.
- Removed the old OpenWeather/AQICN fetchers, tests, and fixtures. The live
  check now calls only Open-Meteo and prints row count and column names.
- Tests use saved sample JSON fixtures. The initial test run caught an
  outdated assertion for the newly requested supporting fields; updating that
  expected field list fixed it. The final suite passed 13 tests.

## Step 1 - Backfill feasibility check

- Added a Karachi backfill check that requests historical weather and air
  quality in consecutive 14-day ranges, with one second between requests.
  The published free limits are 600 calls/minute, 5,000/hour, 10,000/day, and
  300,000/month; the check's maximum planned volume is far below these caps.
- The runner preserves each attempted range under ignored `data/raw/`, records
  hourly coverage, per-column missingness and longest gaps, and writes a report
  even when an endpoint blocks or returns HTTP 429. It tries 6 months, 1 year,
  then 2 years, stopping at the first failure.
- Added fixture-suitable tests for date chunking and an HTTP 429 stop. Results
  and any API limitations observed are recorded in `docs/backfill_report.md`.
- The live run completed all three ranges without a rate-limit, block, or
  upgrade response: weather and AQI/UV each returned 17,544 hourly rows for
  10 December 2024 through 10 December 2026, with no missing values in the
  requested fields. The first generated report showed unrelated columns as
  fully missing per endpoint; corrected it to report only fields supplied by
  each endpoint, using saved CSVs without repeating the API requests.
- Final source review confirmed the pricing documentation requires Professional
  or higher for historical APIs. Added this plan-entitlement caveat and direct
  documentation links; a successful unauthenticated request is not proof of
  free-tier entitlement.

## Step 2 - README and attribution

- Documented Karachi, Open-Meteo as the sole source, the required linked
  attribution, the unchanged US EPA AQI 0-500 scale, and the two-year window
  verified by the backfill report. No dashboard link was added.
- Added a focused pytest for these README claims. No implementation problems
  or fixes were needed.

## Step 3 - Time alignment

- Added UTC hourly alignment that removes duplicates (keeping the last input
  row and logging the count), creates a complete hourly range, and leaves
  source-missing target values as NaN. Added per-column contiguous gap reports.
- Added tests for a one-hour value/timestamp, duplicate handling, inserted
  missing hours, UTC awareness, and the gap-report shape. The first run exposed
  that pandas floors a timestamp Series via `.dt.floor`; corrected the accessor
  before rerunning the tests.

## Step 4 - Imputation

- Added per-column bounded-gap fills with boolean imputation indicators,
  circular wind-direction interpolation, precipitation's zero-only rule, and
  nighttime UV handling. Documented the strategy and confirmed no requested
  defaults were changed.
- Night is derived from calculated solar elevation using UTC timestamps and
  configured Karachi coordinates because the hourly fetch does not supply
  sunrise/sunset. Tests cover gaps of 1, 3, and 5 hours, wraparound, flags,
  precipitation conditions, nighttime UV, and input immutability.
- The first test run found a floating-point 360-degree wrap boundary and a
  deprecated pandas date accessor. Normalize 360 to 0, measure circular
  distance in the test, and use the supported day-of-year accessor. The
  corrected focused suite passed all 34 cases.

## Step 5 - Data quality report

- Added a reusable before/after quality summary and a script that joins the
  saved two-year weather and air-quality CSVs, aligns them, imputes by the
  documented rules, and writes `docs/data_quality.md` without further API calls.
- The report includes row counts, UTC date range, per-column missing shares
  before and after, remaining missing rows, and imputed counts. Focused tests
  validate the report values and reject misaligned inputs. Running it on the
  saved two-year CSVs produced 17,544 aligned rows from 10 December 2024
  through 10 December 2026, with no missing or imputed values in the fetched
  columns and no rows remaining incomplete.

## Step 0b - Precipitation probability check

- Rechecked the saved two-year weather CSV: `precip_prob` has 100 distinct
  values, a 2.6806 mean, 85.23% zeros, and mean values of 20.4621 and 1.3129
  for hours with positive and zero `precip_mm`, respectively. The series is
  sparse but varied and informative; the full distributions are in
  `docs/precip_prob_check.md`.
- The Open-Meteo Historical Forecast docs list precipitation probability but
  do not identify its source model for Best Match or specify whether gaps are
  missing or derived. That provenance remains unverified.

## Step 1 - Features and targets

- The committed feature builder adds calendar/time features, causal rolling
  features, differences, 24-hour lags, and 24-hour-ahead targets. The final
  24 rows remain present with missing targets and are marked as forecast rows.
- Restored and ran the focused implementation's suite as part of the full
  project test run: 64 tests passed. Conventions are documented in
  `docs/features.md`.

## Step 2 - Hopsworks connection

- Added dotenv loading for local credentials and made `HOPSWORKS_HOST`
  optional. Hopsworks Python 5.2.5 accepts the required project and API key
  arguments without a host; the official API docs describe this as the SaaS
  default. A custom host is passed with port 443 only when configured.
- The official pricing page confirms that Free includes one project, Feature
  Store, and Model Registry. It does not publish quantitative storage, feature
  group-count, request-rate, or registry limits; those details remain
  unverified.
- Added network-free tests for safe missing-variable errors and calling login
  without a host. The connection check succeeded and reported project
  `agentweather2005` with no existing feature groups.

## Step 3 - Feature groups and upload

- Added two offline, Hudi-backed groups keyed by UTC `timestamp_utc`, with
  city metadata. The upload uses the Hopsworks Python streaming API and
  explicit `upsert`; the official guide documents updating existing rows with
  the same primary key.
- The first two-year upload read back 17,544 rows in each group, with no
  duplicate timestamps and matching representative rows. A subsequent
  same-data upsert failed in a Hopsworks materialization job
  (`JobExecutionException`); the job log endpoint reported logs unavailable.
  A later read still showed 17,544 rows and no duplicate timestamps in each
  group. The repeated upsert operation is therefore not confirmed end-to-end.
- Added network-free row-preparation and upsert-option tests. The schema is
  documented in `docs/feature_store.md`.

## Step 4 - Naive baseline

- Added a 24-hour lag baseline with an 80/20 chronological split, regression
  metrics, and circular wind-direction errors. Metrics are generated from the
  saved two-year data and recorded in `docs/baseline.md`.

## Step 5 - Hourly ingestion

- Added a live Open-Meteo request for three past days and one forecast day.
  The live source returned 96 UTC hours with complete target values; ingestion
  clips future hours, uses 72 hours for feature history, and upserts the latest
  48 rows.
- Fixture-backed tests with fake feature groups cover clean timestamp
  alignment, documented imputation of a missing hour, repeated upserts without
  duplicates, and a source failure retrying twice before returning non-zero.
- `python -m agentweather.ingest` aligned and imputed its live batch, then
  failed during the Hopsworks offline materialization job with
  `JobExecutionException`. Hopsworks reported `LOGS_UNAVAILABLE` for the
  failed execution; live ingestion persistence is not verified.

## Step 6 - Hourly GitHub Action

- Added an hourly schedule at minute 7 UTC, manual dispatch, Python 3.12 via
  uv, locked dependency sync, a 30-minute timeout, and a non-overlapping
  concurrency group. The workflow does not write commits back to the repo.
- `gh secret list` showed the names `HOPSWORKS_API_KEY`,
  `HOPSWORKS_PROJECT`, and `HOPSWORKS_HOST`. The workflow passes the first
  two; the host is optional because the Hopsworks SDK defaults to its SaaS
  serverless endpoint.
- README now documents Karachi, the Open-Meteo weather and air-quality
  sources, and the schedule.
- The first manual run (GitHub Actions run `49012011090`) failed at
  `uv run --locked python -m agentweather.ingest`. Open-Meteo returned a
  complete batch of 48 rows per group, but the Hopsworks observations upsert
  failed (`ProjectException` in Actions; `JobExecutionException` in a local
  follow-up). The Hopsworks job-log endpoint did not provide logs, so the
  server-side failure cause could not be determined or repaired.
- Read-back after the failure showed 17,544 rows in each group, both ending
  at 10 December 2026 23:00 UTC. No partial ingestion was visible. The
  scheduled ingestion write and repeat-run behavior remain unverified.

## CI fix - test import path (13 December 2026)

- The `tests` workflow failed: `uv run --locked pytest` could not import the
  `scripts` package (`No module named 'scripts'`), while `python -m pytest`
  passed because `-m` puts the working directory on the import path.
- Set `pythonpath = ["."]` and `testpaths = ["tests"]` under
  `[tool.pytest.ini_options]`. Verified with `uv run --locked pytest` in a
  fresh local clone: 78 tests passed.

## Upsert failure: root cause and fix (13 December 2026)

- Root cause, from the stderr log of the failed
  `karachi_observations_1_offline_fg_materialization` executions: every one
  ended with `java.lang.ClassCastException: java.time.Instant cannot be cast to
  java.lang.Long`, thrown in Hudi's `EventTimeRecordMerger` while handling an
  update (Hudi 1.2.0.2.0 bundle, Spark 4.1.3). Version 1 used the timestamp
  column `timestamp_utc` as record key and ordering field. Inserts of new rows
  worked; any write that had to merge an existing row failed.
- Verified: Hopsworks documents `timestamp`, `date` and `bigint` as event-time
  types. Client 5.2.5 uses `hudi_precombine_key`, or else the first primary
  key, as the Hudi ordering field. Not documented: how event time maps to the
  ordering field, and which types offline primary keys may have.
- Fix: version 2 of both groups with the same columns plus bigint `ts_epoch`
  as primary key, event time and precombine key. `store.to_stored_schema`
  derives it and casts each outgoing frame to the stored schema. Version 1 was
  not modified or deleted.
- Verification: inserting 24 rows succeeded, and upserting the same 24 rows
  again succeeded (commit: 0 inserted, 24 updated). The two-year upload read
  back 17,544 rows per group with no duplicates. Two local ingestion runs then
  succeeded: the first inserted 48 rows, the second updated the same 48. Both
  groups held 17,592 rows, no duplicate `ts_epoch` or `timestamp_utc`, newest
  13 December 2026 16:00 UTC. All materialization executions for version 2
  finished `SUCCEEDED`.
- Known gap: 11 December 00:00 to 16:00 UTC is in neither the backfill CSVs nor
  the 48-hour ingestion window, so those 17 hours are missing from version 2.
  Targets for the last 24 backfill rows are also still empty.

## Scheduled ingestion run after the fix (13 December 2026)

- Manual run `49137427631` of the ingest workflow failed. Open-Meteo returned
  48 rows per group; login then raised `ProjectException` within a second,
  before any write.
- Client 5.2.5 raises this when the project lookup by name is rejected. Local
  runs with the same code and default host succeed, so a mismatch in the
  repository secret `HOPSWORKS_PROJECT` or `HOPSWORKS_API_KEY` is the likely
  cause. This is not verified: secret values cannot be read back.
- The workflow is disabled again until this is resolved.
- Follow-up: set `HOPSWORKS_PROJECT` to the project name used locally and ran
  the workflow once more (run `49137848959`). It failed with the same
  `ProjectException`, so the project name alone was not the cause. The
  `HOPSWORKS_API_KEY` secret is the next suspect (not verified). The workflow
  is disabled again.

## Workflow host setting (13 December 2026)

- The three Hopsworks repository secrets were set again from the local
  environment. The ingest workflow now passes `HOPSWORKS_HOST`, and `login`
  drops an empty value, which the client would otherwise read as a host.
- The earlier failed runs had already connected to the default
  `eu-west.cloud.hopsworks.ai:443`, the same address as local runs, so the
  missing host is unlikely to have caused them.

## First successful workflow run (13 December 2026)

- After the secrets were set again, manual run `49138668655` succeeded in
  5 minutes and both groups had no duplicates. No scheduled run had been
  checked at that point.

## Data gap fill (13 December 2026)

- Added `scripts/check_continuity.py`. It found 17 missing hours (11 December
  00:00 to 16:00 UTC) in both groups and 24 rows (10 December) with empty
  targets and a stale forecast flag.
- The first version of the check also reported 47 mismatched targets. All were
  wind directions stored as 0 with a target of 360, so the check now compares
  directions on the circle.
- Added `scripts/backfill_gap.py`, which only widens the hourly run's window.
  Run from 9 December, it wrote 114 rows per group. The re-run check found no
  missing hours, duplicates, empty targets or stale targets (17,610 rows).

## EDA functions (13 December 2026)

- Added `matplotlib` and `statsmodels` with `uv add`, and analysis functions in
  `src/agentweather/eda.py` with tests on small synthetic frames. Renamed the
  imputation night test to `night_hours` so the UV analysis can reuse it.
- Category bounds come from AirNow (AQI) and Canada.ca (UV names and ranges,
  a scale it credits to WHO). WHO's own guide refused the fetch with HTTP 403.
  Neither source says how to round decimals; values are rounded to whole
  numbers before binning.

## EDA run (13 December 2026)

- Added `scripts/run_eda.py`. It reads the version-2 observations group and
  writes 33 figures and `results.json` under `docs/eda/`. This run used 17,610
  rows, 10 December 2024 00:00 to 13 December 2026 17:00 UTC.
- Hours of day, months and days are Karachi local time. After a visual check,
  wet-hour intensity was changed to fixed bands and wind-direction cycles to
  points, because a log histogram and a line across north were misleading.

## EDA findings (13 December 2026)

- Added `docs/eda_findings.md`: findings per metric, cross-metric results and
  modelling implications, written from `docs/eda/results.json`, with
  interpretation marked. A script compared the quoted numbers with the results
  and `docs/baseline.md`; only dates and the 168-hour lag label did not match.

## Continuity check before modelling (15 December 2026)

- `scripts/check_continuity.py` found 17,624 rows per group, newest
  14 December 07:00 UTC, with no missing hours, duplicates or stale targets.
- At 14 December 19:12 UTC `gh run list` showed one scheduled run since
  13 December 17:00 UTC (14 December 07:42). The hourly schedule is therefore
  not running every hour.

## Split, metrics and baseline (15 December 2026)

- Added `metrics.py`, `splits.py` and a cached loader in `store.py`; added
  `scikit-learn` and `joblib` with `uv add` for the next part.
- Split of 17,600 rows with targets: train 12,296, validation 2,616, test 2,640.
- The old baseline used the `_lag_24h` feature, which is 48 hours older than the
  target. It now uses the value 24 hours before the target; RMSE is lower in all
  16 validation and test cases. Wind errors were already circular.
- Regenerated `docs/baseline.md` with `scripts/naive_baseline.py`.

## Ridge and Random Forest (15 December 2026)

- Added `models_ml.py` and `scripts/train_ml.py`: one model per target and
  family, 102 inputs, settings chosen by validation RMSE, test scored once.
- Training took 532 seconds. Models are saved in `artifacts/` (not in git) and
  not registered. All 16 reloaded and reproduced the reported test RMSE.
- Results are in `docs/model_results_ml.md`. Several targets do not beat the
  baseline on all three metrics, mostly on MAE; they are listed there.
- Several chosen settings sit at the edge of the tried values (Ridge alpha 0.1
  or 1000, Random Forest `min_samples_leaf` 20), so a wider search may help.

## Hourly schedule investigation (14 December 2026, UTC)

- `gh run list --workflow ingest.yml` showed one scheduled run after the first
  successful run (13 December 17:10): run 49237487830 at 14 December 07:42,
  which succeeded. The cron line `7 * * * *` had 26 slots from 13 December
  18:07 to 14 December 19:07. The list held two scheduled runs in total; the
  other (13 December 07:56) failed before the secrets fix.
- Manual run 49375047062 (14 December 19:38) failed. The Hopsworks job
  `karachi_observations_2_offline_fg_materialization` (execution 325114) raised
  `ArrayIndexOutOfBoundsException` while writing Hudi metadata. The cause is
  unknown.
- One further manual run, 49376048146 (19:43), succeeded.
  `scripts/check_continuity.py` at 19:50 then showed 17,636 rows per group,
  newest 19:00, with no missing hours, duplicate timestamps, empty targets
  older than 24 hours or stale targets.
- Commit e4ddae9 replaced the cron line with two entries, minutes 17 and 47.
  `cancel-in-progress` is false and was not changed.
- Result of the cron change: not yet known, to be checked after 24 hours.

## Upsert retry (16 December 2026)

- Two materialization jobs failed with
  `java.lang.ArrayIndexOutOfBoundsException` (Index 9 and Index 7 out of bounds
  for length 7) from `HoodieMetadataPayload.getInsertValue`, in the metadata
  table partitions `column_stats` and `files`:
  `karachi_observations_2_offline_fg_materialization` (14 December 19:39 UTC,
  execution 325114) and `karachi_features_2_offline_fg_materialization`
  (15 December 15:10 UTC, execution 325543). The cause is unknown.
- Later executions of both jobs succeeded.
- `ingest.py` now tries each upsert up to 3 times, 120 seconds apart, only on
  `JobExecutionException`, and still fails the run if the last attempt fails.
- The workflow `timeout-minutes` went from 30 to 45.
- Effect of the retry: not yet known.


## ML family fixes (17 December 2026)

- Data frozen at the cached snapshot: 17,624 rows, newest 14 December 2026 07:00 UTC.
- Two runs of the previous configuration gave the same chosen settings and the
  same metrics to four decimals. Random Forest predictions differed by at most
  5.7e-14 because threads add the tree outputs in any order; forests now predict
  with one thread.
- `wind_dir_rolling_mean_*` and `wind_dir_rolling_std_*` are no longer model
  inputs (96 inputs). The Feature Store and `features.py` are unchanged. There
  are no sin/cos based rolling features.
- Wider search: 9 Ridge alphas from 0.01 to 10000, 12 Random Forest settings.
  Some chosen values are still at the edge of the grid (alpha 0.01 and 10000,
  min_samples_leaf 5 and 40).
- Worse than before: Random Forest `precip_prob` on test (RMSE 5.38 to 5.84,
  R2 0.22 to 0.08). Better: `precip_mm` RMSE on test for both families.

## SARIMAX (17 December 2026)

- 3 Fourier pairs as exogenous inputs, parameters fitted on the training period
  only, 3 candidate orders per series, chosen by validation RMSE.
- Evaluated on origins 00, 06, 12, 18 UTC: 436 in validation, 440 in test.
- Timing before the run: 20 origins took 1.5 s when re-filtering each one, about
  10 minutes for 876 origins and 9 series. The code uses one filter pass instead,
  and a test shows it equals `apply` on data up to the origin.
- Every chosen model converged. It beats the baseline on all three metrics for
  no target; on `precip_mm` and `precip_prob` it beats RMSE and R2 but not MAE.

## LSTM (17 December 2026)

- Added `tensorflow-cpu` 2.22.0 with Keras 3.16.0. No existing package version
  changed. On Windows the 15 new packages take about 1.6 GB installed.
- The ingestion and test workflows both run `uv sync --locked`, so both now
  install TensorFlow.
- One LSTM, 48 hours of input, 9 outputs. 10 epochs run, epoch 5 kept, about one
  minute of training. A second run gave identical predictions.
- On validation and test it beats the baseline on all three metrics for `aqi`
  and `wind_speed`. It is worse than the baseline for `temperature_c`.

## Two-part rain model (17 December 2026)

- Extra candidate `hurdle_rf` for `precip_mm`: wet classifier plus amount forest
  trained on wet hours, threshold 0.55 chosen by validation MAE.
- It beats the baseline on all three metrics on validation and test, but it
  forecasts rain in only 25 and 28 hours, and its validation MAE (0.0163) is
  close to always forecasting 0 (0.0167).

## Combined comparison (17 December 2026)

- `scripts/compare_models.py` writes `docs/model_results.md` from the saved
  predictions of every model, scored on the same rows.
- Picked by validation RMSE: LSTM for `aqi` and `precip_prob`, Random Forest for
  the other six targets. The `precip_prob` pick is worse than the baseline on
  all three metrics on the test origins.
- No model beats the baseline on all three metrics for `precip_prob` on any of
  the four row sets.

## TensorFlow moved to a train group (17 December 2026)

- `tensorflow-cpu` is now in the `train` dependency group, not in the default
  dependencies. `ci.yml` installs the group; `ingest.yml` is unchanged.
- `uv sync --locked` without the group installs 91 packages on Windows and no
  TensorFlow or Keras.
- Locally, use `uv sync --group train` before running the full tests.

## Retry for temporary server errors (17 December 2026)

- The scheduled run of 17 December 06:39 UTC failed: the first `karachi_features`
  upsert ended in a job failure, and the second raised `RestAPIError`, which was
  not retried. Its status code was not logged.
- `RestAPIError` is now retried for HTTP 500, 502, 503 and 504 only. The log
  records the status code and the Hopsworks error code, never the message.
- Whether the failure above would have been retried is unknown.

## Daily training: fixed config and training code (20 December 2026)

- `model_config.py` and `docs/model_config.md` hold the fixed settings.
- `training.py` reads `karachi_features` version 2, splits off the last 30 days
  and scores every candidate on the same rows (00, 06, 12, 18 UTC).
- The LSTM runs 5 fixed epochs and the hurdle model uses threshold 0.55, so
  nothing is fitted or chosen on validation rows.

## Next 24 hours forecast (20 December 2026)

- `forecast.py` forecasts each target from the newest 24 feature rows, and
  `scripts/forecast_now.py` prints them and warns when the newest row is old.
- Found on 20 December: the `karachi_features` materialization job started at
  05:43 UTC ended KILLED after about 10 hours. The ingestion runs in between
  logged success although the offline table stayed at 01:00 UTC. Not fixed.

## Model Registry code (20 December 2026)

- Smoke test on the free project: a dummy model was registered, read back with
  its metrics and file, and deleted. No count or size limit was found.
- `registry.py` keeps one model per target, registers only winners and keeps the
  registered model if it cannot be downloaded.

## Dashboard dependency group (20 December 2026)

- New `app` dependency group with `streamlit` and `plotly`. It is not a default
  group, so ingestion and the tests workflow do not install it.
- `uv.lock` only gained lines: 17 packages added, no existing version changed.
- Test installs into an empty folder worked for Linux and Windows, Python 3.12.

## First registry run (20 December 2026)

- Dry run, real run and a second real run of `scripts/train_daily.py` on 17,762
  rows, newest 01:00 UTC. All 8 targets were registered as version 1; the second
  run kept all of them, as expected on unchanged data.
- Champions: LSTM for `aqi`, `precip_prob`, `humidity_pct`, `wind_speed`; Random
  Forest for `temperature_c`, `uv_index`; hurdle_rf for `precip_mm`; Ridge for
  `wind_dir`. The baseline was not retained for any target.
- `precip_prob` has a lower RMSE than the baseline but a higher MAE.
- After the 16:02 UTC ingestion run the feature table reached 16:00 UTC again.

## Dashboard data layer (20 December 2026)

- `dashboard_data.py` gives each page a frame with fixed columns, from the
  Feature Store or from marked sample data. See `docs/dashboard.md`.
- Read-only check: 48 observation rows and 8 registered models were read;
  `forecast_ledger` and the log tables did not exist and came back empty.

## Dashboard pages (20 December 2026)

- `app/streamlit_app.py` and seven pages under `app/pages/`.
- A real read failed once in the query service and `observations` also failed
  with `FileExistsError` while two test processes logged in together. Reads now
  run one at a time and are tried twice; a failed read is not cached.

## Dashboard check and docs (20 December 2026)

- AppTest ran the start page and all seven pages with the sample and Feature
  Store backends without exceptions. Headless mode answered HTTP 200.
- Forecast and Agent activity were viewed in a browser at 1400 pixels wide with
  sample data; an overlapping UV label, odd probability ticks and unnamed model
  captions were fixed. Narrow screens were not checked.
- `docs/dashboard.md` and the README say how to run it.

## False ingestion success during a hung materialization (20 December 2026)

- The scheduled runs at 06:28, 11:11 and 13:27 UTC reported success without
  materializing features. No `karachi_features` materialization execution was
  launched for them, and the group stayed at 01:00 UTC.
- Cause: while the last execution is unfinished, the client (5.2.5) warns,
  returns without launching the job, and `insert(wait=True)` returns normally.
  The rows had already been sent to Kafka. The warning was not in the logs
  because ingestion discards stderr around the upsert.
- The unfinished execution was 335601, submitted at 05:43 UTC by the run that
  GitHub later cancelled at its 45-minute limit. It ended `KILLED` after
  9 h 58 min. Why it hung and what killed it are not known: it has no logs.
- Execution 337085 (16:08 UTC) caught the group up, but left the 19 December
  14:00 row with empty targets and the 09:00 row with stale ones. A likely
  cause, not verified, is that several queued versions of a row share the same
  ordering value `ts_epoch`, so an older one can win.
- Guard 1: before each group's upsert, ingestion waits up to 10 minutes for the
  group's last execution to finish, then fails without writing to that group.
  It never stops an execution.
- Guard 2: ingestion records the client's skip warning and fails the run,
  saying the rows were not materialized. A test calls the client's own check,
  so a changed message fails the tests.

## LLM client with fallbacks and call records (20 December 2026)

- `llm/client.py` tries two Groq models, then the caller's template, and records
  every attempt. See `docs/llm_fallback.md`.
- Tested with fake providers only. No real Groq call was made: no
  `GROQ_API_KEY` was available.

## Six log groups in the Feature Store (20 December 2026)

- `logstore.py` defines the groups and writes them through ingestion's retry and
  guards. See `docs/feature_store.md`.
- Each group got one test row (key 1, dated 1 January 2000); all six read back
  with one row and their materialization jobs succeeded. The rows cannot be
  deleted without Spark.
- For the dashboard: skip rows dated 2000, and count only `status == "success"`
  rows with a fallback level above 0 as fallbacks (every attempt is a row).

## Alert rules (20 December 2026)

- `alerts.py` turns a 24 hour forecast into `alert_log` rows for AQI, UV, heat,
  cold, heavy rain and strong wind. See `docs/alert_rules.md`.
- Thresholds from `scripts/alert_thresholds.py` are proposed, to be confirmed by
  Humna.

## Drift functions (20 December 2026)

- `drift.py` has PSI, the KS test and the RMSE error ratio;
  `scripts/drift_explore.py` measured their week-to-week size over two years.
- The usual PSI cutoff of 0.25 would fire in every week here. Candidate sets are
  in `docs/drift_thresholds.md`, to be chosen and justified by Humna.

## Decision rules tightened (20 December 2026)

- Every candidate, SARIMAX included, is scored on all validation rows; scoring
  SARIMAX on 720 rows instead of 120 added 0.2 s.
- Rain targets use a longer window until it has 50 wet hours (proposed): 104
  days and 54 wet hours this time, against 9 wet hours in the last 30 days.
- A new champion needs an RMSE at least 2 percent lower than the registered one.
- Live run: `wind_dir` was replaced, v1 ridge (59.93) by v2 lstm (56.70), and
  `load_champions` returned version 2. The other seven were kept.
- The registered `precip_mm` and `precip_prob` models were trained on 1,761 of
  the 2,496 rows of the new window, which favours them in the comparison.
- `docs/units.md`: wind speed is in m/s.

## Daily training workflow (20 December 2026)

- `.github/workflows/train.yml`: 02:23 and 14:23 UTC and by hand, concurrency
  group `train`, 45 minute limit, fails first if a Hopsworks secret is empty.
- `scripts/train_daily.py` stops if the newest feature row is over 6 hours old,
  and writes the window row counts and decision table to the job summary.
- The workflow has not been run. `docs/model_registry.md` written on the runner
  is discarded, because the job commits nothing.

## Dashboard: test rows, fallback counts, sample switch (20 December 2026)

- The log groups' test rows (`created_at` 946684800) are left out on every page.
- A fallback is a delivered answer from level 1 or higher; failed attempts are
  listed apart and not counted as calls.
- Sample data only with `DASHBOARD_BACKEND=sample`; empty tables say
  "No data yet". The start page is now "Home" in the sidebar.
- UV category names are credited to Environment and Climate Change Canada.
- Seen in the browser at 1280 and 390 pixels; at 390 the wind chart labels and
  chart toolbar overlapped and were fixed.

## Training documentation (20 December 2026)

- `docs/training.md` describes the daily run, its rules, how to run it and read
  the decision table, and its known limitations.
- The README has a workflow table. Its old statement that ingestion runs at
  minute 7 was out of date.

## Agents (22 December 2026)

- `src/agentweather/agents/`: LangGraph graph forecast, alert, report, drift; `scripts/run_agents.py`; optional dependency group `agents` (langgraph 1.3.5).
- Ledger update check: an upsert of the test row with the same `created_at` and a later `updated_at` took effect (actual_value 0.0 to 42.0), so the ledger is updated in place.
- First real local run: 6 log writes of 106 to 124 s each, 812 s in all. Groq returned HTTP 401 on every attempt, so alerts and the report used their templates.
- `.github/workflows/agents.yml` was pushed in commit `95e4548` and runs on a schedule (`7 */3 * * *`) and by hand. Drift-triggered training is off (`DRIFT_TRAIN_ENABLED = False`).

## Explanations: SHAP and LIME (22 December 2026)

- New dependency group `explain` (shap 0.54.1, lime 0.2.0.1; 8 packages more than the default install). Default, train, agents and app installs unchanged at 90, 105, 111 and 107 packages.
- `src/agentweather/explain/` and `scripts/compute_explanations.py` explain the 8 champions: global SHAP per input, one LIME explanation of the newest row. Hurdle: separate methods for the wet probability and the amount. LSTM units are real units (saved `target_std`), `wind_dir` is sin/cos.
- New feature group `explanations` v1: 609 rows written in one batch (126 s), read back with unique ids, job FINISHED/SUCCEEDED. Docs: `docs/explainability.md`.
- `.github/workflows/explain.yml` was pushed in commit `51f3844` with manual dispatch only (the cron line is commented out). GitHub lists two manual runs on 23 December 2026, both finished with success.

## Dashboard: explanations, forecast age, past forecasts, drift (23 December 2026)

- Explainability page now reads the `explanations` group (SHAP and LIME charts per metric, `fit_score` beside every LIME chart, one unit per chart). Forecast and Weather report pages show the forecast origin and its age, with a warning over 8 hours. The Forecast page compares the last 48 hours of forecasts with actuals. The Drift page shows each statistic with its stored threshold and `triggered` flag. Details in `docs/dashboard.md`.
- Every page is run with AppTest in `tests/test_dashboard_pages.py` (sample, empty and filled Feature Store).

## Public dashboard from a snapshot (23 December 2026)

- `scripts/export_dashboard_data.py` writes what the pages show to CSV files and a
  manifest (about 157 KB), and refuses on a failed read or secret-like text.
- New backend `DASHBOARD_BACKEND=snapshot`; every page shows the export time and
  warns after 8 hours. All 8 pages matched the Feature Store backend in AppTest.
- `app/requirements.txt` and `docs/deployment.md` for Streamlit Community Cloud;
  not yet deployed.
- `publish_dashboard_data.yml` was pushed after review (744d0a3); its first run,
  started by hand, succeeded and created the `dashboard-data` branch.

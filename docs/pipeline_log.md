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

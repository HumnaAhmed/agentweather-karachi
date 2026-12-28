# Fallbacks and safety nets

This page lists what the project does when something fails, so the approach can
be read in one place.

The Hopsworks free-tier compute is used up at the time of writing (28 December
2026): Feature Store writes fail while reads and Model Registry downloads still
work (as reported by Humna; NOT VERIFIED here, no Hopsworks access was made).
The mechanics of that case are in [degraded_mode.md](degraded_mode.md).

How to read the marks: **VERIFIED** means the statement was read in the code or
a test in this repository. **NOT VERIFIED** means it was not. A test listed
here was read or found by name; it shows what the test checks, not that the
behaviour has been seen on a live run. Line numbers are as of commit `39e414b`.
Paths without a folder are under `src/agentweather/`; tests are under `tests/`.

## Language model

### Model A, then model B, then template text

- **Trigger:** a call to Groq fails: no key, timeout, HTTP error, unreadable,
  empty or cut-off answer. VERIFIED
- **What it does:** tries `openai/gpt-oss-120b`, then `openai/gpt-oss-20b`,
  then returns the text the caller built from the numbers. After the first HTTP
  429 it waits once, at most 5 seconds. It never raises. VERIFIED
- **Dashboard:** the weather report page says which provider wrote the report
  and the fallback level. The agent activity page shows the share of answers
  from a fallback and lists failed and fallback calls. VERIFIED
- **Logged in:** every attempt in `agent_call_log` with status `success`,
  `failed` or `fallback_template`; all but successes also in
  `agent_failure_log`. Only the error class and HTTP status are kept, and values
  of secret environment variables are removed before writing
  ([llm_fallback.md](llm_fallback.md)). VERIFIED
- **Code:** `llm/client.py:117-172`, `agents/logbuffer.py:35-40`
- **Test:** `test_llm_client.py:39`, `:50`, `:65`, `:105`, `:121`
- **Limit:** both models are from one provider, so a Groq outage or a bad key
  stops both. VERIFIED (`docs/llm_fallback.md`)

### Alert wording check

- **Trigger:** the model's answer lacks one of the three audience lines for any
  alert, has an unfinished sentence, or contains a number that is not in that
  alert's facts. VERIFIED
- **What it does:** discards the whole answer and uses the template sentences
  for all alerts of the run. The rules, not the model, decide which alerts
  exist. VERIFIED
- **Dashboard:** the alerts appear with the template text. The alert itself
  does not say whether a model or a template wrote it. VERIFIED (no provider
  column in `alert_log`)
- **Logged in:** `agent_failure_log`, error `WordingMismatch`. VERIFIED
- **Code:** `agents/alert_agent.py:31-72`
- **Test:** `test_agents_text.py:68`, `:81`, `:90`
- **Limit:** the check covers form and numbers only. It cannot tell whether the
  advice is sound or whether a given number is used for the wrong thing.
  VERIFIED

### Weather report sanity check

- **Trigger:** the model text is empty, outside 200 to 1500 characters, has a
  leftover placeholder, has no number, or has a number that is not in the given
  facts. VERIFIED
- **What it does:** stores the template report, marked provider `template`,
  fallback level 3. VERIFIED
- **Dashboard:** the weather report page says a fallback was used (level 3).
  VERIFIED
- **Logged in:** `agent_failure_log`, error `SanityCheckFailed: <reason>`. The
  same attempt stays `success` in `agent_call_log`, because the call itself
  worked. VERIFIED
- **Code:** `agents/report_agent.py:99-125` and `:195-200`
- **Test:** `test_agents_text.py:128`, `:138`, `:146`
- **Limit:** a real number attached to the wrong quantity passes. VERIFIED
  (stated in the code)

## Stale data and degraded mode

### Freshness guard and degraded forecast

- **Trigger:** the newest stored feature row is more than 6 hours old, or the
  feature group cannot be read. VERIFIED
- **What it does:** builds observations and features in memory from 16 days of
  Open-Meteo data with the ingestion code, and forecasts with the champions from
  the Model Registry. If Open-Meteo fails, or its newest hour is over 6 hours
  old, no forecast is made and the run fails; alerts and report are skipped.
  VERIFIED
- **Dashboard:** the degraded banner and the newer forecast. VERIFIED
- **Logged in:** the job summary (`DEGRADED MODE` with the reason), a workflow
  warning, and `degraded.json`. A refusal is logged as `StaleDataError` in
  `agent_failure_log`. VERIFIED
- **Code:** `agents/degraded.py:69-111`, `agents/forecast_agent.py:35-39` and
  `:133-141`
- **Test:** `test_degraded.py:68`, `:79`, `:98`;
  `test_agents_forecast.py:56`; `test_degraded_parity.py:39`, `:59` (the live
  comparison runs only when `AGENTWEATHER_LIVE_PARITY=1`)
- **Limit:** Open-Meteo revises recent hours, so features built in memory can
  differ from stored ones; the differences seen once are listed in
  [degraded_mode.md](degraded_mode.md). Unreadable ledger and drift logs are
  treated as empty, so that run fills in no past actual values. VERIFIED

### The FEATURE_STORE_WRITES switch and the single write attempt

- **Trigger:** the repository variable `FEATURE_STORE_WRITES` is `off`, or the
  run is degraded for another reason. VERIFIED
- **What it does:** with `off`, no write is attempted. In a degraded run without
  it, each table is tried once, with no retry and no wait. Nothing is sent while
  an earlier materialization job is unfinished. Rows not written go to
  `logs/<table>_unsent.csv`. VERIFIED
- **Dashboard:** this run's results still arrive through the publisher (below).
  VERIFIED (code)
- **Logged in:** the job summary lists each table as `not attempted` or
  `FAILED`; the workflow uploads `logs/` as the artifact `unsent-logs`, kept
  for 7 days. VERIFIED
- **Code:** `agents/degraded.py:64-66` and `:165-191`, `agents/live.py:111-116`,
  `.github/workflows/agents.yml:66-74`
- **Test:** `test_degraded.py:52`, `:63`, `:150`, `:165`, `:171`, `:178`. The
  artifact upload and its retention have no test.
- **Limit:** the switch affects the agents run only; ingestion, training and
  explanations still try to write. There is no replay script. VERIFIED
  (`docs/degraded_mode.md`)

### Writes in a normal run

- **Trigger:** a log table write fails in a run that is not degraded. VERIFIED
- **What it does:** up to 3 attempts for a failed Hopsworks job or a temporary
  server error, 30 seconds apart, after waiting for any unfinished job; then the
  rows are kept in `logs/`. VERIFIED
- **Dashboard:** those rows are missing until they are replayed. NOT VERIFIED
  (follows from the code, not observed)
- **Logged in:** the run log and job summary; `unsent-logs`. VERIFIED
- **Code:** `logstore.py:160-196`, `ingest.py:233`, `agents/logbuffer.py:54-71`
- **Test:** `test_logstore.py:73`, `:82`, `:91`;
  `test_agents_logbuffer.py:5`
- **Limit:** there is no replay script. VERIFIED (`docs/degraded_mode.md`)

### Exit code of the agents run

- **Trigger:** the end of every agents run. VERIFIED
- **What it does:** a normal run exits non-zero if no forecast was made or any
  write failed. A degraded run exits 0 when the forecast, alert and report steps
  worked, even if writes failed, so that the publisher runs. A step that raises
  is caught, logged and does not stop the later steps. VERIFIED
- **Dashboard:** nothing directly. A successful run is followed by a publish.
  VERIFIED
- **Logged in:** workflow status, job summary, `::warning` and `::error` lines;
  a caught step error goes to `agent_failure_log` as `node_error`. VERIFIED
- **Code:** `scripts/run_agents.py:85-88` and `:149-162`,
  `agents/guard.py:8-18`
- **Test:** `test_run_agents.py:99`, `:105`, `:109`; `test_degraded.py:195`;
  `test_agents_graph.py:27`
- **Limit:** in a normal run the exit code looks only at the forecast and the
  writes, so a failed alert or report step can still end green. In either mode a
  failed drift step does not change the exit code. VERIFIED

## Publishing and dashboard

### Snapshot design

- **Trigger:** this is how the public dashboard always works. VERIFIED
  (`docs/deployment.md`, `dashboard_data.py`)
- **What it does:** a workflow exports small files to the branch
  `dashboard-data`; the deployed dashboard reads only those files and needs no
  Hopsworks key. An export is refused if a table cannot be read, observations or
  the model table are empty, something looks like a secret, or the total is over
  2 MB. A refused export writes nothing, so the last good snapshot stays.
  VERIFIED
- **Dashboard:** a file that cannot be fetched shows an error for that table.
  Sample data is never shown unless asked for. VERIFIED
- **Logged in:** the publish run (`Export refused: <reason>`). VERIFIED
- **Code:** `scripts/export_dashboard_data.py:108-121` and `:235-264`,
  `dashboard_data.py:289-296`, `.github/workflows/publish_dashboard_data.yml`
- **Test:** `test_export_dashboard_data.py:62`, `:80`, `:94`;
  `test_dashboard_pages.py:240`; `test_dashboard_data.py:144`
- **Limit:** pages cache the files for 5 minutes, and nothing new appears if
  the publish workflow itself stops; only the age warning shows that. VERIFIED

### Publisher overlay and "older never replaces newer"

- **Trigger:** a publish after a degraded agents run, or while the last degraded
  run is still newer than anything the Feature Store holds. VERIFIED
- **What it does:** merges the degraded run's tables and the published snapshot
  into the export. While degraded, published rows win over the export and the
  new degraded run wins over both. Once the Feature Store holds a newer agents
  run, the export wins. The manifest carries `"mode": "degraded"` with the time
  and reasons. VERIFIED
- **Dashboard:** the degraded run's forecast, alerts, report, calls and drift
  rows. VERIFIED
- **Logged in:** `manifest.json` on `dashboard-data`. VERIFIED
- **Code:** `scripts/export_dashboard_data.py:124-204`,
  `publish_dashboard_data.yml:51-81`
- **Test:** `test_export_dashboard_data.py:162`, `:172`, `:181`, `:193`,
  `:203`; `test_degraded.py:110`. The workflow steps have no test.
- **Limit:** the artifact download is allowed to fail, and the publish then
  goes on without that run's results. The model table and explanations are not
  merged. A waiting publish can be dropped by GitHub if another one queues
  behind it. VERIFIED for the first two; NOT VERIFIED (GitHub behaviour,
  described in `degraded_mode.md`) for the last.

### Banner and age warnings

- **Trigger:** the manifest has a `degraded` entry; or a forecast or report is
  over 8 hours old; or the newest observation is over 3 hours old; or the
  snapshot is over 8 hours old. VERIFIED
- **What it does:** shows a warning; the data is still shown. VERIFIED
- **Dashboard:** "Degraded mode: forecasts computed outside the Feature Store
  because Hopsworks free-tier compute is exhausted", with the time generated, on
  every page; or a line saying how many hours old the data is. VERIFIED
- **Logged in:** nowhere; it is shown on the page only. NOT VERIFIED
- **Code:** `app/common.py:64-77`, `:121-132`, `:145-160`;
  `app/pages/1_Forecast.py`; `dashboard_data.py:40`, `:61`, `:64`
- **Test:** `test_dashboard_pages.py:129`, `:144`, `:226`, `:255`;
  `test_dashboard_data.py:136`
- **Limit:** the banner gives the same cause whatever made the run degraded,
  for example stale stored features because ingestion stopped. VERIFIED

## Drift and training

### Model drift check skipped in degraded mode

- **Trigger:** a degraded run. VERIFIED
- **What it does:** checks data drift as usual; writes one model drift row per
  target with no number, because degraded forecasts are not in the ledger.
  VERIFIED
- **Dashboard:** the Drift page shows those rows as not checked. VERIFIED
- **Logged in:** `drift_log`, action `skipped: degraded mode`. VERIFIED
- **Code:** `agents/degraded.py:141-162`
- **Test:** `test_degraded.py:98`
- **Limit:** model error during the outage is not measured until the rows are
  replayed. VERIFIED (`docs/degraded_mode.md`)

### A degraded run never requests training

- **Trigger:** a degraded run, whatever data drift finds. VERIFIED
- **What it does:** sets `train_needed` to false, so the workflow does not start
  training. VERIFIED
- **Dashboard:** triggered rows read "triggered; degraded mode, no training".
  VERIFIED
- **Logged in:** `drift_log` and workflow warnings. VERIFIED
- **Code:** `agents/degraded.py:148-150` and `:162`,
  `.github/workflows/agents.yml:82-84`
- **Test:** `test_degraded.py:98`
- **Limit:** real drift during an outage starts no training. VERIFIED

### DRIFT_TRAIN_ENABLED

- **Trigger:** the setting is `False`, which it is now. VERIFIED
- **What it does:** drift is computed and logged, but never requests training.
  VERIFIED
- **Dashboard:** triggered rows read "triggered; drift training is switched
  off". VERIFIED
- **Logged in:** `drift_log`. VERIFIED
- **Code:** `agents/drift_config.py:12`, `agents/drift_agent.py:87-99`
- **Test:** `test_agents_drift.py:75`, `:144`
- **Limit:** drift starts no retraining while it is off; the daily training
  workflow is separate. VERIFIED

### Stale-data guard in training

- **Trigger:** the newest row in `karachi_features` is more than 6 hours old, or
  there is none. VERIFIED
- **What it does:** stops before training. Nothing is trained or registered, so
  the current champions stay. VERIFIED
- **Dashboard:** no message; the model table does not change. NOT VERIFIED
- **Logged in:** the failed training run, message starting "Stale data". VERIFIED
- **Code:** `scripts/train_daily.py:18-31`
- **Test:** `test_train_daily.py:18`, `:23`, `:28`
- **Limit:** unlike the agents run, training has no in-memory fallback, so no
  model is updated while ingestion cannot write. VERIFIED

## Fetching and ingestion

### Retries for Open-Meteo

- **Trigger:** a request error or HTTP 429, 500, 502, 503 or 504. VERIFIED
- **What it does:** each request is tried twice, 0.25 s apart. If the resulting
  batch is unusable, ingestion (and the degraded feature build) fetches it once
  more, 1 s later. Then it fails without writing. VERIFIED
- **Dashboard:** nothing directly; data gets older and the age warnings appear.
  NOT VERIFIED
- **Logged in:** warnings in the run log. VERIFIED
- **Code:** `sources/_common.py:78-115`, `ingest.py:119-156`
- **Test:** `test_sources_common.py:6` (one timeout); `test_ingest.py:145`
- **Limit:** only short outages are covered. The HTTP status retry has no test
  that was found. VERIFIED for the first point; NOT VERIFIED for the second.

### Gaps in the data

- **Trigger:** missing hours or values in what Open-Meteo returns. VERIFIED
- **What it does:** fills only short gaps: straight-line filling up to 3 or 6
  hours depending on the column, with separate rules for rain, UV and wind
  direction, and flags filled values. If something required is still missing,
  the batch is refused. Each hourly run rewrites the last 48 hours, so a missed
  run is covered by a later one within that span. A history chunk that returns
  nothing is skipped without stopping the backfill. VERIFIED
- **Dashboard:** filled values look like any other. NOT VERIFIED
- **Logged in:** the ingestion log gives the number of filled values. VERIFIED
- **Code:** `imputation.py`, `ingest.py:47-116`, `sources/open_meteo.py:168-198`
- **Test:** `test_imputation.py:33-128`; `test_ingest.py:101`, `:113`
- **Limit:** a filled value is an estimate, and filling inside a gap uses the
  value after it. VERIFIED

### Retries for ingestion writes

- **Trigger:** a failed Hopsworks job or HTTP 500, 502, 503 or 504 on write.
  VERIFIED
- **What it does:** waits for an unfinished job (up to 600 s), then up to 3
  attempts, 120 s apart. Permission and other errors are not retried. The
  workflow is scheduled twice an hour. VERIFIED
- **Dashboard:** nothing directly; data gets older if every attempt fails. NOT
  VERIFIED
- **Logged in:** the ingestion run log, error class and codes only. VERIFIED
- **Code:** `ingest.py:185-290`, `.github/workflows/ingest.yml`
- **Test:** `test_ingest.py:200`, `:215`, `:228`, `:254`, `:268`, `:282`,
  `:343`
- **Limit:** ingestion keeps no local copy of rows it could not write; a later
  run can only fetch them again. VERIFIED (no such code in `ingest.py`)

## Scheduling

### External timer for the agents run

- **Trigger:** a cron-job.org timer, every 3 hours at minute 7 Asia/Karachi
  time, whether or not GitHub's own schedule fires. NOT VERIFIED (cron-job.org
  settings, reported by Humna, not visible in the repository)
- **What it does:** starts `agents.yml` through `workflow_dispatch`, as a normal
  run. The GitHub schedule stays as a backup. VERIFIED (the workflow accepts
  both); NOT VERIFIED (the timer's request)
- **Dashboard:** a newer forecast, with nothing to say which timer started the
  run. NOT VERIFIED
- **Logged in:** GitHub Actions, as `workflow_dispatch`, the same as a run
  started by hand. NOT VERIFIED (any history kept by cron-job.org)
- **Code:** `.github/workflows/agents.yml` (`on` and `concurrency`); the timer
  service is cron-job.org
- **Test:** none
- **Limit:** depends on a third-party service and on one token that expires on
  26 February 2027; after that only the GitHub schedule is left. In normal mode
  the two schedules can double the number of runs (up to 16 a day instead of 8)
  and the Hopsworks compute used; keeping only one of them is planned, not done.
  NOT VERIFIED (reported by Humna; no run in normal mode with both)

## Design decision: agents every 3 hours

The agents workflow is scheduled every 3 hours. The reason is written in
[agents.md](agents.md).

The mentor accepted the 3-hour schedule and the degraded fallback in a written
reply to Humna on 28 December 2026 (relayed by Humna). The mentor said usage
resets per account cycle but did not give the date, so the reset date is still
NOT VERIFIED.

## What a fallback cannot do

- The model does not see the newest observation for most of the hours it
  forecasts. Each model looks 24 hours ahead of the row it reads, so every
  forecast hour except the last uses an older row. VERIFIED
  (`agents/forecast_agent.py:144-145`, [agents.md](agents.md))
- Features built in memory are not stored observations; they are what
  Open-Meteo returns at that moment. VERIFIED
- A forecast on the dashboard is as old as the last run, which can be hours old.
  VERIFIED
- Unsent rows are lost 7 days after the run, when the artifact expires, unless
  someone downloads them first. No replay script exists. VERIFIED (retention
  and missing script); the loss itself has not been observed.
- Degraded runs add nothing to the forecast ledger on the Feature Store, so the
  comparison with past forecasts stops moving. VERIFIED
  (`docs/degraded_mode.md`)
- Template texts repeat the numbers; they add no judgement. VERIFIED
- Nothing here restores writing. The free-tier usage is reported to reset per
  account cycle; the reset date is not confirmed. NOT VERIFIED

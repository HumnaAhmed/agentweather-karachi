# Agents

Four LangGraph nodes run in order, once per run (`scripts/run_agents.py`):

```
forecast --> alert --> report --> drift
   |           |          |         |
   |           |          |         +-- drift_log rows, train_needed
   |           |          +-- weather_report_log row
   |           +-- alert_log rows
   +-- forecast_ledger rows (new forecasts + actuals filled in)
```

Code: `src/agentweather/agents/`. Every node gets its dependencies injected
(`state.Deps`), so tests use fakes. Install group: `agents` (langgraph), together
with `train`, because some registered champions are LSTMs.

## The agents

| Agent | Reads | Writes | If it fails |
|---|---|---|---|
| forecast | recent `forecast_ledger`, `karachi_observations`, `karachi_features`, champions in the Model Registry | `forecast_ledger` | Newest feature row over 6 hours old: no forecast, one `agent_failure_log` row (purpose `freshness`), alert and report are skipped with a note. Drift still runs. |
| alert | the forecast, `alerts.py` rules | `alert_log` | No alerts: no LLM call, no rows. One `generate()` call words all alerts together. A wrong number of lines in the answer keeps the templates and logs `WordingMismatch`. |
| report | the forecast and alerts | `weather_report_log` | One `generate()` call. A text that fails the sanity check (below) is replaced by the numeric template and logged as `SanityCheckFailed`. |
| drift | features, ledger with actuals, `drift_log`, registry metrics | `drift_log` | Skipped parts say "not enough data" in the row instead of a number. |

A node never raises into the graph: the exception class is caught, added to the
run's problems, and one `agent_failure_log` row is written (status `failed`,
purpose `node_error`). Only the class name is kept, never the message.

## Degraded mode

When the stored features are over 6 hours old, or `FEATURE_STORE_WRITES=off`,
the run is degraded: the freshness rule above then applies to Open-Meteo, failed
writes do not fail the run, and model drift is skipped. See
[degraded_mode.md](degraded_mode.md).

## Report check

The prompt tells the model not to greet, not to name a time of day, to state only
the given facts and ranges and clock times, to describe no trends or timing that
is not in the numbers, and to add no number. The answer is accepted only if it is
200 to 1500 characters, has a digit, has no placeholder (`{}`, `<>`, `[...]`,
`None`, `nan`, `TODO`) and every number in it is in the facts of the prompt (a
number may be rounded: 16 matches 16.1). Otherwise the numeric template is stored
and a failure row (`SanityCheckFailed: number 31 is not in the given facts`, with
the rejected text) is logged. The check cannot catch a real number used for the
wrong thing: the first real report put 44 % humidity "later in the day" when it was
the 10:00 value, and 44 is in the facts. The prompt rules address that, the check
does not.

## Fallbacks

`llm.client.generate` tries Groq `openai/gpt-oss-120b`, then `openai/gpt-oss-20b`,
then returns the template text built from the numbers (fallback level 3). Every
attempt is a row in `agent_call_log`; failed attempts and the template fallback
are also in `agent_failure_log`. The alert `reason` column always keeps the
rule's own wording; `message_text` is the model's wording or the template.
A report that the sanity check rejects is stored as the template (provider
`template`), the rejected text is kept in the failure row.

## Forecast ledger

One row per run, metric and target hour (8 x 24 = 192). All rows of a run share
one `origin_time_utc` (the newest feature row) and have `horizon_hours` 1 to 24.

At the start of each run the agent reads the ledger rows of the last 7 days, and
for rows whose target time has passed and that have no `actual_value` it takes
the value from `karachi_observations` (these are the aligned, imputed values),
sets `abs_error` (circular for `wind_dir`) and `updated_at`. `created_at`, the
event time, is unchanged. These updated rows and the new forecast rows go into
the same single ledger write. Rows older than 7 days that never got an actual stay
empty. Checked on 22 December 2026 with the test row: an upsert with the same
`created_at` and a later `updated_at` replaced the row.

### Ids

`forecast_id = origin_epoch_seconds * 1000 + metric_index * 100 + hour_index`

- `origin_epoch_seconds`: the newest feature row of the run, a whole hour.
- `metric_index`: position in `TARGET_COLUMNS` (0 to 7).
- `hour_index`: 0 to 23, the target hours of that metric in time order.

Example: origin 2026-12-22 12:00 UTC is 1797940800 seconds, so `aqi` hour 0 is
`1797940800000`. About 1.8e12, far below the bigint limit of 9.2e18, and never
close to the test row's key 1. The same forecast always gets the same ids, so
running it twice upserts rather than duplicates; the agent also skips ids that
the recent ledger already holds.

## Drift and the training switch

Settings are in `src/agentweather/agents/drift_config.py`. The thresholds were
chosen by Humna on 23 December 2026 from `docs/drift_thresholds_agent_windows.md`:
PSI and KS use each variable's own p99 (set C); the error ratio uses each target's
own p95 (set B), except `precip_mm` and `precip_prob`, which are logged (and marked
triggered when over their limit) but never set `train_needed`
(`ERROR_RATIO_LOG_ONLY`). The minimum of 24 hours with actuals is still provisional.

- Data drift: PSI and KS of the 8 targets (wind direction as sine and cosine),
  `pm2_5_ug_m3` and `pm10_ug_m3`; the last 168 hours against the 168 hours before.
- Model drift: error ratio per target, the RMSE of the last 168 hours of ledger rows
  with actuals divided by the champion's validation RMSE. The validation RMSE is the
  Model Registry metric of the newest version (the same number as the model card;
  the card is the fallback). At least 24 distinct target hours with actuals are
  needed (provisional); otherwise the row says "not enough data" and has no number.
- A triggered row prints a `::warning::` line naming the metric, drift type and
  score, and the job summary lists it. Drift never fails the run.
- One row per (kind, feature or target): kinds `data_psi`, `data_ks`,
  `model_error_ratio`; 30 rows per run.
- `DRIFT_TRAIN_ENABLED = False` by default: drift is computed and logged, and a
  triggered row says "drift training is switched off", but `train_needed` is never
  set. **To turn it on**, set it to `True` in `drift_config.py` and commit. Then
  `train_needed` is set when a threshold is crossed and no row in `drift_log` with
  action `train_requested` is less than 24 hours old, so training cannot loop. The
  workflow's `train_on_drift` job then starts `train.yml`.

## Limits of the forecast

The models are direct 24-hour-ahead models: a forecast for hour T is made from
the feature row of hour T minus 24 hours. The forecast for the next hours
therefore does not use the newest observation, and the weather report is limited
by that: it describes the next 24 hours as seen from a day earlier, not from now.
The ledger stores one origin per run (the newest feature row) and
`horizon_hours` 1 to 24 counted from it; the dashboard needs a single origin to
pick the newest forecast. When ingestion is a few hours behind, the first forecast
hours may already be in the past.

## Log writes

Log rows are buffered in memory and written once per table at the end of the run
(also when the graph crashes), skipping empty tables. Each write waits for a
materialization job. A failed write does not stop the other writes: the rows are
kept in `logs/<table>_unsent.csv`, the summary names the tables that failed and how
many rows were kept, and the run ends with a non-zero exit code (a dry run never does).
The workflow also uploads the `logs/` folder as the artifact `unsent-logs` (kept 7 days,
also after a failed run), so the unsent rows survive the end of the runner.
A normal run makes up to 6 writes (`forecast_ledger`,
`agent_call_log`, `agent_failure_log`, `drift_log`, `alert_log`,
`weather_report_log`), one after another.

Measured, 22 December 2026, local: 6 writes of 106 to 124 s each, whole run 812 s;
a `--dry-run` took 145 s. The workflow (`.github/workflows/agents.yml`, pushed in
commit 95e4548) is in use. Its schedule is `7 */3 * * *` (every 3 hours at minute 7),
and it can also be started by hand. The agents run every 3 hours, not every hour, because each run took about 11 to 14 minutes in normal mode (based on the GitHub Actions run list) and uses Hopsworks computing resources. In degraded mode, runs took only 3 to 4 minutes. Ingestion is scheduled every hour, so new data is normally available every hour. I also considered Groq limits: 10 requests per minute and 100 requests per day, according to the documentation. The mentor accepted this schedule on 28 December 2026 as a design decision. The trade-off is that forecasts can be older than 3 hours: GitHub can start scheduled runs late or skip them, and between 26 and 28 December 2026 it started the scheduled agent runs 4 to 10 hours apart (7 runs in about 41 hours instead of about 14), so the dashboard forecast was up to about 10 hours old; the dashboard warns after 8 hours.
It runs independently of ingestion: no workflow triggers it or waits for another,
so it works on whatever data ingestion (minutes 17 and 47) and training (23 past 02
and 14) have stored by then. Extra training on drift is currently switched off
(`DRIFT_TRAIN_ENABLED = False`). The job has a 45 minute limit: about 145 s of work, 6 x about 2 min of writes, up to
10 min of install (not measured) is about 24 min. A manual run with `dry_run`
passes `--dry-run --with-llm`: nothing is written, the Groq secret is tested. The
job `train_on_drift` runs only when the agents job outputs `train_needed=true`
and it is not a dry run; it starts `train.yml` with `gh workflow run` and the
job's `GITHUB_TOKEN` (`actions: write` on that job only).

## External timer

Reported by Humna, 28 December 2026. **VERIFIED** marks what was read in
`.github/workflows/agents.yml`; **NOT VERIFIED** marks what the repository does
not show.

- Why: between 26 and 28 December 2026 GitHub started the scheduled agent runs
  4 to 10 hours apart (7 runs in about 41 hours instead of about 14). GitHub's
  troubleshooting documentation says scheduled events can be delayed and some
  may be dropped under high load (documentation not re-read here).
- A timer on cron-job.org starts `agents.yml` through the GitHub REST
  `workflow_dispatch` endpoint (POST, body `{"ref":"main"}`) every 3 hours at
  minute 7, Asia/Karachi time: 19:07, 22:07, 01:07 UTC and so on. NOT VERIFIED
  (cron-job.org settings, reported by Humna, not visible in the repository)
- The workflow accepts `workflow_dispatch`, and with no inputs `dry_run` and
  `test_dispatch` are false, so a timer run is a normal run. VERIFIED
- The GitHub schedule (`7 */3 * * *`: 00:07, 03:07 UTC and so on) stays as a
  backup. VERIFIED
- The two schedules do not coincide; together they can start a run every 1 to 2
  hours. In normal mode that could roughly double the runs per day (up to 16
  instead of 8) and the Hopsworks compute they use. Plan, not done yet: before
  normal mode resumes, keep only one of the two schedules.
- Timer runs appear in GitHub Actions as `workflow_dispatch`, like runs started
  by hand.
- The timer uses a fine-grained access token limited to this repository, with
  Actions read and write permission. It is stored only in the timer service,
  never in the repository, and expires on 26 February 2027. NOT VERIFIED
  (cron-job.org settings and token)
- The first timer run was run 52314781494, 28 December 2026 at 14:25 UTC
  (GitHub lists it as `workflow_dispatch`, successful). It was a manual "Test
  run" from cron-job.org, not a scheduled one. NOT VERIFIED (that it came from
  cron-job.org)
- The mentor confirmed in a written answer that an external timer starting the
  workflow through `workflow_dispatch` is acceptable if it is documented
  (relayed by Humna).
- Concurrency: the group is `agents` with `cancel-in-progress: false`.
  VERIFIED. At most one run waits, and a newer waiting run replaces an older
  one. NOT VERIFIED today (GitHub behaviour)

## Known limits

- The first real run (22 December 2026) used an old Groq key that answered HTTP 401,
  so the alert and the report rows from that run are templates. With the new key a
  dry run got answers from `openai/gpt-oss-120b` at fallback level 0.
- `agent_call_log` counts the model answer of a report that the sanity check
  rejected as a delivered call; the template used instead is in `weather_report_log`.
- Model drift has no value until the ledger holds 24 hours with actuals.
- The graph tests are skipped where langgraph is not installed; `ci.yml` installs the
  `agents` group, so CI runs them.

## Can a job start another workflow with GITHUB_TOKEN?

Yes, with `permissions: actions: write` on the job, and `workflow_dispatch` is
the event to use. Run on 23 December 2026: Agents run 51298150550 (started by hand
with `test_dispatch`, which only runs `train_on_drift`) started Daily training
run 51298187325, and both succeeded.

- "workflow_dispatch and repository_dispatch events always create workflow
  runs", under "Triggering a workflow from a workflow" in
  <https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow>
  (other events created with GITHUB_TOKEN do not start runs). Read 22 December 2026.
- The endpoint `POST /repos/{owner}/{repo}/actions/workflows/{workflow_id}/dispatches`
  is listed with `write` access under repository permission "Actions" for installation
  access tokens in
  <https://docs.github.com/en/rest/authentication/permissions-required-for-github-apps>,
  read 22 December 2026. That the GITHUB_TOKEN counts as an installation access token
  was not checked in this session.

So drift-triggered training uses `gh workflow run train.yml` from the agents
workflow. `workflow_call` on train.yml is not needed.

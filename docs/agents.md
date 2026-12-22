# Agents

Four LangGraph nodes run in order: forecast, alert, report, drift. This file is
extended as each part is built; the sections below are the ones that exist so far.

## Forecast ledger ids

`forecast_id = origin_epoch_seconds * 1000 + metric_index * 100 + hour_index`

- `origin_epoch_seconds`: the newest feature row of the run, a whole hour.
- `metric_index`: position in `TARGET_COLUMNS` (0 to 7).
- `hour_index`: 0 to 23, the target hours of that metric in time order.

Example: origin 2026-12-22 12:00 UTC is 1782129600 seconds, so `aqi` hour 0 is
`1782129600000`. About 1.8e12, far below the bigint limit of 9.2e18, and never
close to the test row's key 1. The same forecast always gets the same ids, so
running it twice upserts rather than duplicates; the agent also skips ids that
the recent ledger already holds.

## Limits of the forecast

The models are direct 24-hour-ahead models: a forecast for hour T is made from
the feature row of hour T minus 24 hours. The forecast for the next hours
therefore does not use the newest observation, and the weather report is limited
by that: it describes the next 24 hours as seen from a day earlier, not from now.
The ledger stores one origin per run (the newest feature row) and
`horizon_hours` 1 to 24 counted from it; the dashboard needs a single origin to
pick the newest forecast.

## Can a job start another workflow with GITHUB_TOKEN?

Yes, with `permissions: actions: write` on the job, and `workflow_dispatch` is
the event to use. Not run yet: no workflow of this project has dispatched
another.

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

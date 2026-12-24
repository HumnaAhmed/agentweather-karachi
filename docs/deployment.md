# Deploying the dashboard

The public dashboard runs on Streamlit Community Cloud and holds no secret. A
GitHub workflow exports what the pages show into small CSV files on the branch
`dashboard-data` of this public repository, and the app reads those files.

```
Hopsworks -> publish_dashboard_data.yml -> branch dashboard-data -> Streamlit app
             (key in GitHub secrets)       (public files)           (no key)
```

## Before you start

1. `publish_dashboard_data.yml` must be on `main`. GitHub only starts a
   `workflow_run` workflow from the default branch.
2. The repository secrets `HOPSWORKS_API_KEY`, `HOPSWORKS_PROJECT` and
   `HOPSWORKS_HOST` must be set (the other workflows use the same ones).
3. Make the first export: GitHub, **Actions**, **Publish dashboard data**, **Run
   workflow**, branch `main`, **Run workflow**. Wait for the green tick.
4. Switch to the branch `dashboard-data` on GitHub. It should hold one commit with
   `manifest.json` and ten CSV files.

Everything on that branch is public: forecasts, observations, alerts, the weather
report text, model metrics, explanations, and the agent call log without prompts
and responses.

## Deploy (in your browser)

The button names are from the Streamlit documentation read on 23 December 2026.

1. Open https://share.streamlit.io and sign in with the GitHub account that can
   see the repository. Accept the access it asks for only if you agree with it.
2. Click **Create app** (upper right).
3. At "Do you already have an app?", click **Yup, I have an app**.
4. Repository: `HumnaAhmed/agentweather-karachi`. Branch: `main`. File path:
   `app/streamlit_app.py`.
5. Optional: choose the address in **App URL**.
6. Click **Advanced settings**. Python version: **3.12**. In **Secrets**, paste
   these two lines. Neither is a secret; this box is how Community Cloud sets
   environment variables.

   ```toml
   DASHBOARD_BACKEND = "snapshot"
   DASHBOARD_SNAPSHOT_URL = "https://raw.githubusercontent.com/HumnaAhmed/agentweather-karachi/dashboard-data/"
   ```

7. Click **Save**, then start the app (the documentation names no further button; if
   the form shows **Deploy**, click it) and wait for the
   install to finish.

Do not paste any Hopsworks or Groq value here.

## Check that it works

- The Home page shows the latest observation and, at the bottom, "Data exported at
  ... (... ago)" in Karachi time.
- No page shows "SAMPLE DATA" or a red error.
- Forecast, Weather report, Agent activity, Model performance, Explainability and
  Drift show data.
- Compare the export time with `manifest.json` on the `dashboard-data` branch
  (it is in UTC; Karachi is 5 hours ahead).

| What you see | Likely cause |
|---|---|
| "DASHBOARD_SNAPSHOT_URL is not set" | The second line of the secrets is missing |
| "could not fetch ...csv: HTTPError" | The branch or file does not exist yet, or the address is wrong |
| "Could not read ... (ModuleNotFoundError)" | `DASHBOARD_BACKEND` is not set, so the app tries Hopsworks |
| "This data is N hours old" | Exports stopped: look at the runs of **Publish dashboard data** |

Logs: open the app and click **Manage app** (lower right).

## Change, restart, roll back

- A push to `main` updates the app by itself.
- Restart: in your workspace, the app's menu, **Reboot**.
- Settings and secrets: the app's menu, **Settings**.
- Roll back the code: revert the bad commit on `main`
  (`git revert <commit>`, then push). The app follows.
- Roll back the data: the branch keeps no history. Fix the cause and run the
  workflow again. A failed or refused export leaves the previous files in place.
- Take the app offline: the app's menu, **Delete**.
- Stop publishing: GitHub, **Actions**, **Publish dashboard data**, the menu,
  **Disable workflow**.

An app without visitors for 12 hours goes to sleep; a visitor can wake it.

## Why a snapshot instead of reading Hopsworks directly

For:

- The Hopsworks key stays in GitHub. A public app, or its host, never has it.
- Pages load from a few small files instead of logging in and reading whole tables.
- Visitors put no load on the Feature Store.
- The app installs far fewer packages (`app/requirements.txt`).

Against:

- The data is only as fresh as the last export. GitHub can delay scheduled runs by
  hours. The pages show the export time and warn after 8 hours
  (`SNAPSHOT_OLD_AFTER_HOURS`).
- After an export, up to about 10 more minutes can pass: GitHub lets the files be
  cached for 5 minutes and the app keeps them for 5 (`SNAPSHOT_CACHE_SECONDS`).
- Files are fetched one by one, so for a few minutes around an export a page can
  mix the old and the new one.
- The exported data is public.
- Only recent rows are exported (the constants at the top of
  `scripts/export_dashboard_data.py`).
- One more workflow that can fail.

## How the workflow runs

- It follows a **successful** run of Hourly ingestion, Agents, Explanations or
  Daily training, and can be started by hand.
- A `workflow_run` run uses the workflow file, and `actions/checkout` takes the
  latest commit, of the default branch, whatever branch the earlier run was on. A
  changed exporter or workflow therefore has effect only once it is on `main`.
- It pushes one new commit with no parent over `dashboard-data`, so the history
  does not grow. A push made with `GITHUB_TOKEN` starts no other workflow.
- It reads the published snapshot first, and after an agents run it also
  downloads that run's artifact (`actions: read`), so that results of a degraded
  run are published and newer data is never replaced by older. See
  [degraded_mode.md](degraded_mode.md).
- GitHub does not say whether `workflow_run` follows a training run that the
  Agents workflow started with `GITHUB_TOKEN`. If it does not, the next ingestion
  run publishes the new models.

## The requirements file

Community Cloud uses the first dependency file it finds, looking next to the app
file before the repository root. `app/requirements.txt` is therefore used instead
of the root `uv.lock`, which would install Hopsworks. Regenerate it after changing
the `app` group:

```powershell
uv export --locked --only-group app --no-emit-project --no-hashes --no-annotate -o app/requirements.txt
```

## Sources read on 23 December 2026

- [Events that trigger workflows](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows) (`workflow_run`)
- [GITHUB_TOKEN](https://docs.github.com/en/actions/concepts/security/github_token)
- [actions/checkout](https://github.com/actions/checkout) (which commit it fetches)
- [App dependencies](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/app-dependencies)
- [Deploy your app](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy)
- [Secrets management](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management)
- [Manage your app](https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app)

The Streamlit pages do not say that top-level secrets become environment
variables. That was checked in the installed Streamlit 1.68 source
(`runtime/secrets.py`), not on Community Cloud.

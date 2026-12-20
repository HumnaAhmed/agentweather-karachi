# Daily training

## What a run does

`scripts/train_daily.py` does this, in order:

1. Reads `karachi_features` v2 from the Feature Store.
2. Stops if the newest row is more than 6 hours old.
3. Trains each model family on the older rows, with the fixed settings in
   [model_config.md](model_config.md). Nothing is searched.
4. Scores them on the newest rows, which were not used for training.
5. Picks a champion for each of the 8 targets and compares it with the model
   already in the Model Registry.
6. Registers it only if it is good enough, and prints the decision table.

Each model predicts the value 24 hours after the row it is given. Units are in
[units.md](units.md).

## Rules

**Validation window.** The last 30 days of rows that have a target. Training
ends 24 hours before it starts. Every family, SARIMAX included, is scored on
every row of the window.

**Sparse target rule.** For `precip_mm` and `precip_prob` the window is
stretched back, up to 180 days, until it has 50 wet hours (`precip_mm` above
0). The number 50 is proposed, not agreed. If 180 days are not enough, the
registered model is kept; a target with no registered model yet is still
registered.

**Eligible.** A candidate whose RMSE is below the baseline's. The baseline
repeats the current value. The `beats all three` column (RMSE, MAE and R2) is
for information and decides nothing.

**Champion.** The eligible candidate with the lowest RMSE, otherwise the
baseline.

**2 percent margin.** The champion replaces the registered model only if its
RMSE on the same rows is at least 2 percent lower. A first registration needs no
margin. A registered model that downloads but cannot be loaded or scored is
replaced.

**Freshness guard.** With a newest row more than 6 hours old, the run stops with
`Stale data` before anything is trained or registered. It applies to local runs
and dry runs too. Fix the hourly ingestion, then run again.

## Run it locally

`HOPSWORKS_API_KEY` and `HOPSWORKS_PROJECT` must be set, in the environment or
in `.env`. `HOPSWORKS_HOST` is optional.

```powershell
uv sync --locked --group train
```

A dry run trains and compares, and writes nothing to the Registry:

```powershell
uv run --locked --group train python scripts/train_daily.py --dry-run
```

A real run can replace models in the live Registry, and rewrites
[model_registry.md](model_registry.md):

```powershell
uv run --locked --group train python scripts/train_daily.py
```

On the development laptop the runs took between 6 and 12 minutes.

## Run it on GitHub

The `Daily training` workflow (`.github/workflows/train.yml`) runs at 02:23 and
14:23 UTC (07:23 and 19:23 in Pakistan). To start it by hand:

```powershell
gh workflow run train.yml
```

Find the run, then follow it, using the number from the first command:

```powershell
gh run list --workflow train.yml --limit 3
```

```powershell
gh run watch <run-id> --exit-status
```

```powershell
gh run view <run-id> --log
```

The job summary (row counts and decision table) is on the run's page in the
browser:

```powershell
gh run view <run-id> --web
```

The workflow commits nothing, so `model_registry.md` in the repository changes
only after a local run that is committed.

## Reading the decision table

| Column | Meaning |
|---|---|
| Rows, Wet rows | Size of the validation window, and its hours with rain |
| Registered | Version and family now in the Registry |
| Old RMSE | The registered model, scored again on this run's rows |
| Candidate, New RMSE | This run's champion and its score |
| Action | `registered` (first version), `replaced` or `kept`; `would ...` in a dry run |
| Reason | Why |
| Version | The version in the Registry after the run |
| Bytes | Size of a newly saved model |

`Old RMSE` moves from day to day because the rows change, not the model. It can
differ from the RMSE in `model_registry.md`, which is from the day the version
was registered.

## Known limitations

- Validation windows are short. With 30 days, a model is judged on one season,
  and an unusual week can decide.
- The champion is picked and reported on the same rows, so its RMSE is likely to
  be better than what it will achieve on new data.
- A registered model is not refitted on the validation rows, and a kept model
  is not refitted at all. Its training data gets older until it is replaced.
- The forecast for each hour comes from the row 24 hours earlier, so it uses
  nothing observed since then.
- A model registered before the rain window was stretched was trained on some of
  the rows it is now scored on. This favours it. The reason column says how many.
- RMSE for rain is decided by few hours, and 50 wet hours is a proposal.
- Hopsworks free-tier limits on model storage and versions are not known.
- GitHub can delay or skip scheduled runs.

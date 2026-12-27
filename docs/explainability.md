# Explainability

SHAP and LIME explanations of the 8 champion models, computed offline by
`scripts/compute_explanations.py` and stored in the feature group
`explanations` (version 1). The dashboard only reads that table. It never loads
TensorFlow, the models, shap or lime (the `explain` dependency group is not part
of the `app` group), so the pages stay fast and light.

Written on 22 December 2026: 609 rows, origin 2026-12-22 09:00 UTC (the newest
feature row), champion versions as registered that day.

## What the methods can and cannot say

- **SHAP** shows how the model's output depends on its inputs: how much each input
  moved the forecast away from its average. It is about the model, not the
  weather. It is not cause and effect: a large value for `pm2_5_ug_m3` means the
  model leans on it, not that particles change the AQI by themselves. Inputs that
  move together (many rolling means and lags here) share their credit in
  arbitrary ways.
- **Global SHAP importance** is the mean absolute SHAP value over the last 168
  origin rows (7 days). It is never negative and has no direction.
- **LIME** fits a straight line to the model around one row (the newest origin)
  and reports its weights. It describes the model near that one hour only, with a
  signed weight per input: change of the output per standard deviation of the
  input. Its quality is `fit_score`, the R squared of that line; a low value means
  the model is not close to a line there and the weights should not be trusted.
- Neither says how good the forecast is. See `docs/model_registry.md` for that.

## Methods per model family

| Family (champions on 22 Dec 2026) | Global | Local |
|---|---|---|
| random forest (`temperature_c`, `uv_index`) | `shap`: TreeExplainer, one forest of 100 trees | `lime` on the forecast, top 20 inputs |
| hurdle_rf (`precip_mm`) | `shap_wet_probability` (classifier, unit probability) and `shap_wet_amount` (regressor, unit mm) | `lime_wet_probability` |
| ridge (none today) | `shap`: LinearExplainer on the scaled inputs | `lime` |
| LSTM (`aqi`, `precip_prob`, `humidity_pct`, `wind_speed`, `wind_dir`) | `shap`: GradientExplainer | `lime` (`lime_sin` and `lime_cos` for `wind_dir`) |
| baseline, SARIMAX | no model to explain, no rows | none |

The fallback `permutation_importance` (rise of RMSE when one input is shuffled)
exists for an LSTM whose SHAP fails. It is a different method and is stored under
its own name, never as `shap`. It was not needed on 22 December.

### Hurdle model (`precip_mm`)

The hurdle forecast is the regressor's amount if the classifier's wet probability
is above 0.55, otherwise exactly 0. That final output is flat for a dry hour, so
LIME on it is empty. **`lime_wet_probability` explains the probability of rain,
not the final millimetres.** Its `fit_score` was 0.50, the lowest of all rows.
`shap_wet_amount` explains the amount the regressor gives for a wet hour; it is
not the forecast either, unless the hour is wet.

### `wind_dir`

The LSTM predicts the sine and cosine of the direction. Importances are in
sin/cos units (unit `sin/cos`); no degrees are invented. SHAP is the mean over the
two outputs; LIME is given per output (`lime_sin`, `lime_cos`).

### LSTM

- The network reads 48 hours of 15 inputs. SHAP values are summed over the 48
  time steps to one number per input, so the table says which input matters, not
  which hour of the window.
- LIME treats the window as 720 separate inputs (48 hours x 15) and its weights are
  summed per input over the hours.
- Values are in real units: the attribution of the scaled output is multiplied by
  the saved `target_std` of the model. This is the same scaling the model trained
  with (`lstm.py:136` scales the targets with `target_mean` and `target_std`,
  `lstm.py:91` undoes it, `predictors.py:85-86` saves them with the model).
- GradientExplainer is an approximation (expected gradients, sampled). Measured on
  `aqi` and `wind_dir` only, before the full run, on 168 windows with 100 samples:
  the sum of the attributions correlates 0.96 to 0.99 with the model's output
  difference to the background, and misses it by 9 to 17 percent on average (23
  and 12 percent with 50 windows). The other LSTM targets were not measured.
- LIME R squared in the stored run: 0.70 to 0.95 for the LSTM rows, 0.77 to 0.99
  for the forests, 0.50 for the hurdle. Earlier, with only the top 20 of the 720
  inputs kept, LSTM values were 0.2 to 0.7.

## Settings

| Setting | Value |
|---|---|
| Origin | the newest row of `karachi_features` |
| SHAP sample (`sample_size` of global rows) | the last 168 origin rows |
| Background, LSTM | 30 windows: one a day over the last 30 days |
| Background, linear | the last 1,440 rows (60 days) |
| LIME (`sample_size` 1) | the newest row; 5,000 perturbed samples; trained on the last 60 days (LSTM: every 6th window) |
| Seeds | 42 for SHAP and LIME |
| LSTM SHAP | `nsamples` 100 |

## The table

`explanations`, feature group version 1, Hudi, primary key and event time as
bigint like the six log tables; no timestamp column.

| Column | Meaning |
|---|---|
| `event_id` | key: origin seconds x 100000 + metric index x 10000 + method index x 1000 + feature index |
| `created_at` | when the run wrote it (UTC epoch seconds); event time |
| `metric` | the target, for example `aqi` |
| `model_name`, `model_version` | the champion that was explained |
| `method` | `shap`, `shap_wet_probability`, `shap_wet_amount`, `lime`, `lime_wet_probability`, `lime_sin`, `lime_cos` or `permutation_importance` |
| `scope` | `global` (SHAP, permutation) or `local` (LIME) |
| `feature` | the input name |
| `importance` | mean absolute SHAP (not negative) or signed LIME weight |
| `rank` | 1 is the largest absolute importance within the method |
| `origin_time` | the explained forecast origin, UTC epoch seconds |
| `sample_size` | rows explained: 168 for global rows, 1 for local rows |
| `fit_score` | LIME's local R squared; empty for SHAP rows |
| `unit` | unit of `importance`: the target's unit, `probability`, `mm`, `sin/cos`, or `RMSE ...` for the fallback |

Global rows hold every input (96 for the forests and the hurdle, 15 for the LSTMs);
local rows hold the top 20 (all 15 for an LSTM). The method index is fixed in
`explain/table.py` and must never change. The same origin gives the same ids, so
running the script twice replaces rows. A new origin adds a new set; old sets stay.

The table registers itself in `logstore.TABLES` when `agentweather.explain.table`
is imported, because `logstore.py` is not edited for it.

## What the Explainability page needs

For a later dashboard session. The page currently only lists the registered models.

- Read group `explanations`, version 1, with the columns `metric`, `model_name`,
  `model_version`, `method`, `scope`, `feature`, `importance`, `rank`, `origin_time`,
  `sample_size`, `fit_score`, `unit` and `created_at` (add them to
  `dashboard_data.COLUMNS` and `GROUPS`; times are epoch seconds).
- Show the newest set only: for each `metric` and `method`, the rows with the
  largest `origin_time`, as `latest_forecast` does.
- Bar charts per `metric` and `method`, ordered by `rank`. Never put two units
  on one axis: compare only rows with the same `unit`. Say the unit in the title.
- Show `fit_score` beside every LIME chart and a warning when it is low. Say that
  `lime_wet_probability` is the chance of rain, not the amount.
- Say what the numbers mean in plain words (see "What the methods can and cannot
  say") and that SHAP is not cause and effect.
- `model_version` tells whether the explanation belongs to the champion that is
  registered now.
- The table has no test row.

## Timing and the workflow draft

Local, 22 December 2026, Windows: the script took 396 s in the writing run, of
which 126 s was the one batched write (the materialization job took 121 s).
Computing took 109 s in that run (aqi 27 s, wind_dir 34 s, other LSTMs 9 to 18 s,
forests and hurdle 0.4 to 3 s) and 54 s in an earlier dry run; the difference was
not investigated.

`.github/workflows/explain.yml` runs `scripts/compute_explanations.py` with
`--group train --group explain` and a 40 minute limit. It has been run by hand
twice, both successfully, on 23 December 2026: a dry run (run 51288186594, 08:36
UTC) and a writing run (run 51288365625, 08:38 UTC). The published SHAP and LIME
charts for `aqi`, `temperature_c`, `wind_speed` and `wind_dir` explain an older
model version than the current champion (checked 27 December 2026); they will be
refreshed after the Hopsworks budget resets.
For now it has manual dispatch only (`dry_run` is on by default); the daily
04:37 UTC cron line is commented out until a manual dry run and one real run have
worked. The runner time is estimated, not measured.

## Verified and not verified

Verified in this session:

- shap 0.54.1 and lime 0.2.0.1 with TensorFlow 2.22.0, Keras 3.16.0 and NumPy
  2.4.6 on Windows: all 8 champions explained.
- The scaling used for the LSTM units (code lines above), and by a test that a
  doubled `target_std` doubles the importance.
- The table: 609 rows read back, unique ids, bigint columns, the job FINISHED/SUCCEEDED.
- The tests with small fake models for each method and for the writer.

Not verified:

- Anything on Linux or on a GitHub runner, including install and run time.
- The approximation error of the LSTMs other than `aqi` and `wind_dir`.
- The linear (ridge) path against a real champion: none is registered; it is
  tested with a fake only.
- The permutation fallback on a real model (fake only).
- How the dashboard will show the table; no dashboard file was changed.

# Drift thresholds

The thresholds in use are set in `src/agentweather/agents/drift_config.py`. They
were chosen by Humna on 23 December 2026 from
`docs/drift_thresholds_agent_windows.md` (the agent's own windows), not from the
week-by-week numbers below. Humna's written justification is in the last section, Humna's choice. The
functions are in `agentweather/drift.py`; the numbers below come from
`python scripts/drift_explore.py`.

## The three measures

- **PSI (population stability index).** The reference window is cut into ten
  bins holding equal shares of its values. PSI says how differently the current
  window falls into those same bins. 0 means identical shares; larger means more
  different. A mostly-zero variable gets fewer bins.
- **KS (Kolmogorov-Smirnov).** The largest gap between the two windows'
  cumulative distributions, from 0 (same) to 1 (no overlap). The test also gives
  a p-value, but it assumes independent values. Neighbouring hours are not
  independent, so use the statistic, not the p-value.
- **Error ratio.** Recent RMSE divided by the validation RMSE of the same
  target. 1 means as accurate as at validation; 1.5 means errors 50% larger.

PSI and KS watch the inputs (data drift). The error ratio watches the forecasts
(model drift) and needs actual values, so it is known a day late. Wind direction
is compared through its sine and cosine; its RMSE uses the shortest angle.

## How large they are naturally

17,624 hourly rows, 10 December 2024 to 14 December 2026 (local copy of
`karachi_features`). Each of 103 weeks is compared with the week before. Winter
is December, January and February.

The error ratio here is not from the champion models, which have no error
history yet. It uses the naive forecast (the value 24 hours earlier): each
week's RMSE over the RMSE of the four weeks before.

### PSI

| Variable | median | p95 | p99 | winter median | winter p95 | winter p99 |
|---|---:|---:|---:|---:|---:|---:|
| aqi | 2.599 | 7.108 | 9.019 | 1.842 | 3.929 | 5.157 |
| temperature_c | 0.367 | 1.641 | 2.083 | 0.178 | 1.450 | 1.739 |
| precip_mm | 0.024 | 0.619 | 1.556 | 0.000 | 0.123 | 0.160 |
| precip_prob | 0.154 | 1.547 | 4.255 | 0.027 | 1.041 | 1.138 |
| humidity_pct | 0.536 | 2.437 | 3.427 | 0.646 | 2.683 | 3.437 |
| uv_index | 0.029 | 0.154 | 0.303 | 0.018 | 0.119 | 0.134 |
| wind_speed | 0.427 | 2.322 | 2.932 | 0.348 | 1.128 | 2.757 |
| wind_dir_sin | 0.514 | 2.394 | 3.844 | 0.511 | 2.171 | 2.882 |
| wind_dir_cos | 0.478 | 1.744 | 2.419 | 0.439 | 1.255 | 1.744 |
| pm2_5 | 0.991 | 3.448 | 4.959 | 0.772 | 2.133 | 2.761 |
| pm10 | 1.160 | 4.490 | 6.808 | 1.144 | 3.387 | 3.435 |

### KS statistic

| Variable | median | p95 | p99 | winter median | winter p95 | winter p99 |
|---|---:|---:|---:|---:|---:|---:|
| aqi | 0.458 | 0.883 | 0.922 | 0.363 | 0.694 | 0.710 |
| temperature_c | 0.185 | 0.367 | 0.405 | 0.119 | 0.345 | 0.374 |
| precip_mm | 0.012 | 0.285 | 0.357 | 0.000 | 0.024 | 0.028 |
| precip_prob | 0.060 | 0.438 | 0.628 | 0.030 | 0.150 | 0.155 |
| humidity_pct | 0.220 | 0.511 | 0.649 | 0.232 | 0.624 | 0.647 |
| uv_index | 0.054 | 0.118 | 0.137 | 0.042 | 0.070 | 0.085 |
| wind_speed | 0.208 | 0.517 | 0.565 | 0.202 | 0.455 | 0.472 |
| wind_dir_sin | 0.262 | 0.579 | 0.678 | 0.268 | 0.571 | 0.610 |
| wind_dir_cos | 0.226 | 0.398 | 0.458 | 0.196 | 0.406 | 0.447 |
| pm2_5 | 0.304 | 0.664 | 0.838 | 0.250 | 0.499 | 0.525 |
| pm10 | 0.327 | 0.729 | 0.845 | 0.298 | 0.610 | 0.658 |

### Error ratio (naive forecast)

| Target | median | p95 | p99 | winter median | winter p95 | winter p99 |
|---|---:|---:|---:|---:|---:|---:|
| aqi | 0.940 | 1.813 | 2.431 | 0.968 | 1.529 | 2.215 |
| temperature_c | 0.900 | 2.036 | 2.345 | 0.977 | 1.571 | 2.130 |
| precip_prob | 0.390 | 4.554 | 16.765 | 0.121 | 2.634 | 2.756 |
| humidity_pct | 0.879 | 1.958 | 2.821 | 0.989 | 1.366 | 1.744 |
| uv_index | 0.876 | 2.079 | 3.346 | 0.995 | 2.975 | 7.129 |
| wind_speed | 0.963 | 1.444 | 1.916 | 0.985 | 1.375 | 1.879 |
| wind_dir | 0.872 | 1.901 | 3.241 | 0.978 | 1.318 | 1.396 |
| precip_mm | 0.251 | 10.876 | 18.747 | 0.070 | 10.844 | 16.382 |

The two rain ratios are very unstable: most weeks are nearly dry.

## The usual PSI cutoffs do not fit this data

The common rule of thumb reads PSI below 0.10 as little shift and above 0.25 as
a significant one. Source: the abstract of B. Yurdakul, "Statistical Properties
of Population Stability Index", PhD dissertation, Western Michigan University,
2018, <https://scholarworks.wmich.edu/dissertations/3208/>, read 20 December
2026 (only the abstract was read, and its middle range came through garbled).
The abstract also notes that these benchmarks are used without reference to
error rates.

Here, PSI above 0.25 occurs in 65.5% of checks, and every one of the 103 weeks
has at least one variable above it. Two one-week windows of hourly weather are
short, strongly autocorrelated and often differ for ordinary reasons.

## Candidate threshold sets

"Weeks alarmed" is the share of the 103 weeks with at least one variable over
the limit. History has no labelled drift, so these are alarm rates, not measured
false alarm or miss rates.

| Set | PSI | weeks alarmed | KS | weeks alarmed | Error ratio | weeks alarmed |
|---|---|---:|---|---:|---|---:|
| A: one limit, sensitive | 1.0 | 96.1% | 0.5 | 50.5% | 1.25 | 71.7% |
| B: each variable's p95 | own p95 | 38.8% | own p95 | 32.0% | own p95 | 25.3% |
| C: each variable's p99 | own p99 | 16.5% | own p99 | 15.5% | own p99 | 7.1% |

- **A** is simple and misses little, but alarms so often, mostly on ordinary
  weather, that it would soon be ignored. PSI 1.0 is no use as a trigger.
- **B** alarms about one week in four to two in five per measure. It catches
  moderate changes and still raises many false alarms.
- **C** is quiet. It is likely to miss a moderate or slow drift.

For single limits instead: PSI above 3.0 alarms in 45.6% of weeks, KS above 0.7
in 18.4%, and an error ratio above 2.0 in 32.3%.

Points to weigh when choosing:

- The p95 and p99 limits were taken from the same data they are rated on, so
  real alarm rates are likely to be higher.
- Acting only when two measures agree, or two weeks in a row, would cut false
  alarms and delay detection. This was not measured.
- A longer reference window, or the same weeks of the previous year, would
  absorb some of the season. This was not measured.
- The error ratio is closest to what matters (are forecasts getting worse), but
  should be recalculated from the champions' own errors once the ledger has
  enough actual values.

## Humna's choice

Why not the usual PSI limit of 0.25: in my week-by-week check of the two-year history, PSI went above 0.25 in 65.5% of the checks, and every one of the 103 weeks had at least one variable above it. This is because two weeks can have different weather even under normal conditions, so a higher PSI does not always mean there is a real problem.

Data drift: the agent compares the last 168 hours with the 168 hours before, every 3 hours. I used each variable's own p99 as the limit (alarms on 15.4% of days for PSI and 13.7% for KS) because weather changes on its own, so data drift is only a signal, not a reason to retrain by itself.

Model drift: I used each variable's own p95 for the error ratio (alarms on 27.5% of days, counting all eight targets including the two rain targets, measured with a naive-forecast stand-in) because this measure directly shows whether the forecast is getting worse, so I want it to be more sensitive. A false alarm costs only the time needed to train a new model, and the new model is used only if its validation error is more than 2% lower than the current model's.

Rain ratios: rain ratios are only logged, not used as triggers, because most weeks have very little rain, which makes the ratio unstable and unreliable.

What I do not know: the history has no labelled drift, so these are alarm rates, not real false-alarm or miss rates. The p95 and p99 limits were taken from the same data they are tested on, so the actual alarm rate on new data could be higher. I will recompute the error ratio from the champions' own errors once the ledger has enough actual values.

Training on drift: training on drift is switched off for now (DRIFT_TRAIN_ENABLED = False). Training and writing need Hopsworks compute, and the free-tier budget is used up at the moment. I will switch it on after the budget is available again and I have checked a normal-mode run.

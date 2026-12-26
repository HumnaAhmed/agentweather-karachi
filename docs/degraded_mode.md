# Degraded mode

When the Hopsworks free-tier compute is used up, writes to the Feature Store are
refused while reads and Model Registry downloads still work. Degraded mode keeps
the forecasts, alerts and report coming during that time.

## When a run is degraded

| Condition | Effect |
|---|---|
| Newest `karachi_features` row over 6 hours old, or the group cannot be read | Features are built in memory from 16 days of Open-Meteo data with the ingestion code. Champions come from the Model Registry as usual. |
| Repository variable `FEATURE_STORE_WRITES` is `off` | No write is attempted; rows go straight to `logs/`. Fresh stored features are still used. |

If Open-Meteo fails, or its newest hour is over 6 hours old, the forecast agent
refuses to forecast and the run fails, as before.

To set the switch: GitHub, **Settings**, **Secrets and variables**, **Actions**,
**Variables**, name `FEATURE_STORE_WRITES`, value `off`. Delete it to write again.

The switch affects the agents run only. Ingestion, training and explanations
still try to write.

## Writes

With the switch not set, a degraded run tries each table once: no retry and no
120 second wait. Rows that were not written are kept in
`logs/<table>_unsent.csv` with the columns of the table, so they can be replayed
later. There is no replay script yet.

A degraded run ends with exit code 0 when the forecast, alert and report steps
worked, even if writes failed. The job summary says `DEGRADED MODE`, gives the
reason and lists every table that was not written.

## Drift

- Data drift is checked on the in-memory features. It needs no extra read.
- Model drift is skipped: the forecasts of degraded runs are not in the ledger.
  The rows say "skipped in degraded mode" and have no number.
- Training is never requested.

## How the dashboard gets the results

The run writes dashboard tables and `degraded.json` to `logs/degraded/`. The
workflow uploads `logs/` as the artifact `unsent-logs`. After a successful agents
run, `publish_dashboard_data.yml` downloads it and lays those tables over its
Feature Store export. It stays the only writer of `dashboard-data`.

Order, so that newer data is never replaced by older:

1. While no agents run newer than the degraded one is in the Feature Store, the
   published snapshot wins over the export, and the new degraded run wins over
   both. Rows with a newer forecast origin or time are kept either way.
2. Once the Feature Store holds a newer run, the export wins and the manifest
   goes back to `"mode": "normal"`.

While degraded, `manifest.json` has `"mode": "degraded"` and the generated time
and reasons, and every dashboard page shows a banner.

## Limits

- The ledger gets no rows from degraded runs. "Past forecasts against what happened"
  first moves forward to about the last hours covered by the 23 December forecasts,
  as their actual values arrive, and then stops.
- The model table comes from the Model Registry as before; explanations are not
  recomputed.
- Model drift of the outage period can only be checked after the rows are replayed.
- GitHub keeps one waiting run per concurrency group. If another publish starts
  waiting behind the one for an agents run, that one can be dropped; the next
  agents run publishes again.
- The artifact is kept for 7 days.

## In-memory features against stored features

Compared on 24 December 2026 over 343 shared hours (9 to 23 December 2026), with
the stored rows of `karachi_features`. Calendar features and imputation flags
were identical. Differences come from Open-Meteo revising recent hours:

| Feature | Largest difference | Hours that differ |
|---|---|---|
| aqi | 8 | 8 |
| pm2_5_ug_m3 | 14.4 | 9 |
| pm10_ug_m3 | 21.1 | 9 |
| temperature_c | 0.1 | 2 |
| humidity_pct | 1 | 1 |
| wind_speed | 0.26 | 3 |
| wind_dir (degrees, around the circle) | 3 | 2 |
| precip_mm, precip_prob, uv_index | 0 | 0 |

Derived features (differences, rolling values, lags, targets) differ by no more
than the value they come from. `is_forecast_row` differs in 17 rows; the models
do not use it.

`tests/test_degraded_parity.py` has two checks. One is offline and exact: the
same source data gives the same rows. The other repeats the comparison above when
`AGENTWEATHER_LIVE_PARITY=1`. Its tolerances are several times the differences
seen, because a later revision can be larger: temperature 1.5, humidity 5, wind
speed 1, wind direction 20, AQI 20, PM2.5 30, PM10 45, rain 1 mm, rain chance 20,
UV 1. The mean difference must stay under a tenth of the tolerance.

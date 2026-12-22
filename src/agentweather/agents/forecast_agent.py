"""The forecast agent: fill in actuals, refuse stale data, forecast, build ledger rows."""

import pandas as pd

from agentweather.agents.state import Deps, RunState
from agentweather.config import TARGET_COLUMNS
from agentweather.forecast import forecast_next_24h
from agentweather.metrics import circular_difference
from agentweather.sources._common import TIME_COLUMN


MAX_DATA_AGE = pd.Timedelta(hours=6)
# Ledger rows older than this are not read, so one that never got an actual stays empty.
LEDGER_LOOKBACK_DAYS = 7
METRIC_INDEX = {metric: index for index, metric in enumerate(TARGET_COLUMNS)}


class StaleDataError(RuntimeError):
    pass


def forecast_id(origin_epoch: int, metric: str, hour_index: int) -> int:
    """origin seconds * 1000 + metric index * 100 + hour index (0 to 23).

    Hour index and metric index stay below 100 and 10, so the three parts never
    overlap. Origins are whole hours, so the same forecast always gets the same id.
    """
    return origin_epoch * 1000 + METRIC_INDEX[metric] * 100 + hour_index


def _epoch(times) -> list[int]:
    return [int(pd.Timestamp(t).timestamp()) for t in times]


def check_freshness(features: pd.DataFrame, now: pd.Timestamp) -> pd.Timestamp:
    newest = features[TIME_COLUMN].max()
    if pd.isna(newest) or now - newest > MAX_DATA_AGE:
        raise StaleDataError(f"newest feature row is {newest}")
    return newest


def ledger_rows(forecast: pd.DataFrame, created_at: int, known_ids=()) -> list[dict]:
    """One row per metric and target hour. Rows already in the ledger are left out."""
    known = set(known_ids)
    rows = []
    for metric, part in forecast.groupby("metric", sort=False):
        part = part.sort_values("target_time_utc")
        for hour_index, row in enumerate(part.itertuples()):
            origin = _epoch([row.origin_time_utc])[0]
            identity = forecast_id(origin, metric, hour_index)
            if identity in known:
                continue
            target = _epoch([row.target_time_utc])[0]
            rows.append({
                "forecast_id": identity, "created_at": created_at, "updated_at": created_at,
                "origin_time_utc": origin, "target_time_utc": target,
                "horizon_hours": (target - origin) // 3600, "metric": metric,
                "value": float(row.value), "model_name": row.model_name,
                "model_version": int(row.model_version),
                "actual_value": None, "abs_error": None,
            })
    return rows


def absolute_error(metric: str, actual: float, predicted: float) -> float:
    if metric == "wind_dir":
        return float(abs(circular_difference(actual, predicted)))
    return float(abs(actual - predicted))


def fill_actuals(ledger: pd.DataFrame, observations: pd.DataFrame, now_epoch: int) -> list[dict]:
    """Updated copies of the ledger rows whose target has passed and have no actual yet.

    Only actual_value, abs_error and updated_at change; created_at (the event
    time) stays, so the new row replaces the old one.
    """
    if ledger.empty or observations.empty:
        return []
    seen = observations.assign(_epoch=_epoch(observations[TIME_COLUMN])).set_index("_epoch")
    due = ledger.loc[(ledger["target_time_utc"] <= now_epoch) & ledger["actual_value"].isna()]
    updated = []
    for row in due.to_dict("records"):
        target = int(row["target_time_utc"])
        if target not in seen.index or row["metric"] not in seen.columns:
            continue
        actual = seen.at[target, row["metric"]]
        if pd.isna(actual):
            continue
        row = {key: (None if pd.isna(value) else value) for key, value in row.items()}
        for key in ("forecast_id", "created_at", "origin_time_utc", "target_time_utc",
                    "horizon_hours", "model_version"):
            row[key] = int(row[key])
        row |= {
            "actual_value": float(actual),
            "abs_error": absolute_error(row["metric"], float(actual), float(row["value"])),
            "updated_at": now_epoch,
        }
        updated.append(row)
    return updated


def _apply(ledger: pd.DataFrame, updates: list[dict]) -> pd.DataFrame:
    if not updates:
        return ledger
    new = pd.DataFrame(updates)
    kept = ledger.loc[~ledger["forecast_id"].isin(new["forecast_id"])]
    return pd.concat([kept, new], ignore_index=True)


def run(state: RunState, deps: Deps) -> dict:
    now = deps.now()
    now_epoch = int(now.timestamp())
    since = now_epoch - LEDGER_LOOKBACK_DAYS * 86400
    problems = []

    ledger = deps.read_ledger(since)
    try:
        # The observation read only needs to reach back to the oldest open target.
        open_rows = ledger.loc[ledger["actual_value"].isna() & (ledger["target_time_utc"] <= now_epoch)]
        updates = []
        if len(open_rows):
            observations = deps.read_observations(int(open_rows["target_time_utc"].min()))
            updates = fill_actuals(ledger, observations, now_epoch)
    except Exception as error:
        kind = type(error).__name__
        deps.log.add_failure("forecast", "actuals", kind)
        problems.append(f"forecast: actuals not filled ({kind})")
        updates = []
    deps.log.add("forecast_ledger", updates)
    ledger = _apply(ledger, updates)
    result = {"ledger": ledger}

    features = deps.read_features()
    result["features"] = features
    try:
        origin = check_freshness(features, now)
    except StaleDataError as error:
        deps.log.add_failure("forecast", "freshness", "StaleDataError")
        result["problems"] = problems + [
            f"forecast: stale data, no forecast made ({error}); alert and report are skipped"]
        return result

    forecast = forecast_next_24h(deps.load_champions(), features)
    # One origin for the whole run: the newest feature row. The models look 24
    # hours ahead of the row they read, so each hour uses an older row (docs/agents.md).
    forecast = forecast.assign(origin_time_utc=origin)
    deps.log.add("forecast_ledger", ledger_rows(forecast, now_epoch, ledger["forecast_id"]))
    result["forecast"] = forecast
    result["problems"] = problems
    return result

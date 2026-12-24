"""The drift agent: data drift (PSI, KS), model drift (error ratio), optional training request."""

import math

import pandas as pd

from agentweather import drift
from agentweather.agents import drift_config as config
from agentweather.agents.forecast_agent import LEDGER_LOOKBACK_DAYS
from agentweather.agents.state import Deps, RunState
from agentweather.config import TARGET_COLUMNS
from agentweather.llm.records import new_event_id
from agentweather.sources._common import TIME_COLUMN


INPUTS = (*TARGET_COLUMNS, "pm2_5_ug_m3", "pm10_ug_m3")


def _row(created_at, kind, metric, name, value, limit, window, note=""):
    triggered = value is not None and not math.isnan(value) and value > limit
    return {
        "event_id": new_event_id(), "created_at": created_at, "kind": kind, "metric": metric,
        "statistic_name": name, "statistic": float("nan") if value is None else float(value),
        "threshold": float(limit), "triggered": bool(triggered),
        "window_description": window + (f"; {note}" if note else ""), "action": "none",
    }


def data_rows(features: pd.DataFrame, created_at: int) -> list[dict]:
    need = config.RECENT_HOURS + config.REFERENCE_HOURS
    kinds = (("data_psi", "psi", config.PSI_LIMITS), ("data_ks", "ks", config.KS_LIMITS))
    if len(features) < need:
        note = f"not enough data: {len(features)} of {need} hourly rows"
        return [_row(created_at, kind, "all inputs", name, None, 0.0, "data windows", note)
                for kind, name, _ in kinds]
    frame = features.sort_values(TIME_COLUMN)
    recent = frame.iloc[-config.RECENT_HOURS:]
    reference = frame.iloc[-need:-config.RECENT_HOURS]
    window = (f"recent {recent[TIME_COLUMN].iloc[0]:%Y-%m-%d %H:%M} to "
              f"{recent[TIME_COLUMN].iloc[-1]:%Y-%m-%d %H:%M} UTC ({config.RECENT_HOURS} h) "
              f"vs the {config.REFERENCE_HOURS} h before")
    found = drift.data_drift(reference, recent, INPUTS)
    rows = []
    for item in found.itertuples():
        for kind, name, limits in kinds:
            rows.append(_row(created_at, kind, item.feature, name, getattr(item, name),
                             limits[item.feature], window))
    return rows


def model_rows(ledger: pd.DataFrame, deps: Deps, created_at: int) -> list[dict]:
    since = created_at - config.RECENT_HOURS * 3600
    done = ledger.loc[ledger["actual_value"].notna() & (ledger["target_time_utc"] >= since)]
    rows = []
    for column in TARGET_COLUMNS:
        limit = config.ERROR_RATIO_LIMITS[column]
        window = f"last {config.RECENT_HOURS} h of ledger rows with actuals"
        part = done.loc[done["metric"] == column]
        # Forecasts from several runs cover the same hour; the newest one counts.
        part = part.sort_values("origin_time_utc").drop_duplicates("target_time_utc", keep="last")
        if len(part) < config.MIN_MODEL_HOURS:
            note = f"not enough data: {len(part)} of {config.MIN_MODEL_HOURS} hours with actuals"
            rows.append(_row(created_at, "model_error_ratio", column, "error_ratio", None, limit,
                             window, note))
            continue
        baseline, source = deps.validation_rmse(column)
        if not baseline or baseline <= 0:
            rows.append(_row(created_at, "model_error_ratio", column, "error_ratio", None, limit,
                             window, f"no validation RMSE ({source})"))
            continue
        ratio = drift.error_ratio(part["actual_value"], part["value"], baseline, column)
        rows.append(_row(created_at, "model_error_ratio", column, "error_ratio", ratio, limit,
                         window, f"{len(part)} hours, validation RMSE {baseline:.4g} from {source}"))
    return rows


def recently_requested(deps: Deps, now_epoch: int) -> int | None:
    """created_at of the newest training request within the cool-down, if any."""
    log = deps.read_drift_log(now_epoch - config.COOLDOWN_HOURS * 3600)
    if log.empty:
        return None
    asked = log.loc[(log["action"] == config.TRAIN_ACTION)
                    & (log["created_at"] > now_epoch - config.COOLDOWN_HOURS * 3600)]
    return int(asked["created_at"].max()) if len(asked) else None


def decide(rows: list[dict], deps: Deps, now_epoch: int) -> bool:
    """Set each row's action; True when this run asks for training."""
    hit = [row for row in rows if row["triggered"]]
    for row in hit:
        if row["kind"] == "model_error_ratio" and row["metric"] in config.ERROR_RATIO_LOG_ONLY:
            row["action"] = "triggered; logged only, this target never requests training"
    hit = [row for row in hit if row["action"] == "none"]
    if not hit:
        return False
    if not config.DRIFT_TRAIN_ENABLED:
        for row in hit:
            row["action"] = "triggered; drift training is switched off"
        return False
    last = recently_requested(deps, now_epoch)
    if last is not None:
        for row in hit:
            row["action"] = f"triggered; no training, one was requested at epoch {last}"
        return False
    for row in hit:
        row["action"] = config.TRAIN_ACTION
    return True


def announce(rows: list[dict]) -> None:
    """A GitHub Actions warning for each triggered row, so the team sees it in the run.

    It only prints; drift never fails the run.
    """
    for row in rows:
        if row["triggered"]:
            print(f"::warning title=Drift::{row['metric']} {row['kind']} {row['statistic_name']} "
                  f"{row['statistic']:.3f} is over its threshold {row['threshold']:g}")


def run(state: RunState, deps: Deps) -> dict:
    now_epoch = int(deps.now().timestamp())
    rows, problems = [], []
    features = state.get("features")
    if features is None:
        features = deps.read_features()
    rows += data_rows(features, now_epoch)
    ledger = state.get("ledger")
    if ledger is None:
        ledger = deps.read_ledger(now_epoch - LEDGER_LOOKBACK_DAYS * 86400)
    rows += model_rows(ledger, deps, now_epoch)
    needed = decide(rows, deps, now_epoch)
    announce(rows)
    deps.log.add("drift_log", rows)
    return {"drift": rows, "train_needed": needed, "problems": problems}

"""Degraded mode: keep forecasting when the Feature Store cannot be written.

A run is degraded when the newest stored feature row is over 6 hours old (the
features are then built in memory from Open-Meteo) or when the repository
variable FEATURE_STORE_WRITES is "off". See docs/degraded_mode.md.
"""

import functools
import json
import logging
import os
import time
import warnings
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from agentweather import dashboard_data as view
from agentweather import ingest, logstore, store
from agentweather.agents import drift_agent, drift_config
from agentweather.agents.forecast_agent import MAX_DATA_AGE
from agentweather.agents.state import Deps, RunState
from agentweather.config import TARGET_COLUMNS
from agentweather.sources import open_meteo
from agentweather.sources._common import TIME_COLUMN


logger = logging.getLogger(__name__)

WRITES_VARIABLE = "FEATURE_STORE_WRITES"
# Open-Meteo days asked for. Drift compares 168 hours with the 168 before them,
# the features need 24 earlier rows and the LSTM 48.
PAST_DAYS = 16
HISTORY_HOURS = PAST_DAYS * 24
WARMUP_HOURS = 24
INFO_FILE = "degraded.json"
# Dashboard table -> log table whose rows of this run go into it.
LOG_TABLES = {
    "alerts": "alert_log",
    "weather_report": "weather_report_log",
    "agent_calls": "agent_call_log",
    "failed_calls": "agent_failure_log",
    "drift_events": "drift_log",
}


@dataclass
class Source:
    """Where this run's features come from."""

    features: pd.DataFrame | None
    # Set only when the features were built in memory.
    observations: pd.DataFrame | None = None
    reasons: list[str] = field(default_factory=list)
    writes_off: bool = False

    @property
    def degraded(self) -> bool:
        return bool(self.reasons)


def writes_off(env=None) -> bool:
    env = os.environ if env is None else env
    return env.get(WRITES_VARIABLE, "").strip().lower() == "off"


def build_in_memory(
    fetcher: Callable[[], pd.DataFrame], now: pd.Timestamp, sleep=time.sleep
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Observations and features as the hourly ingestion would store them.

    Raises IngestionError when Open-Meteo fails or its newest hour is too old.
    """
    observations, features, _ = ingest._fetch_batch(
        fetcher, now, sleep, HISTORY_HOURS, HISTORY_HOURS - WARMUP_HOURS
    )
    newest = features[TIME_COLUMN].max()
    if now - newest > MAX_DATA_AGE:
        raise ingest.IngestionError(f"the newest Open-Meteo hour is {newest}")
    return store.to_stored_schema(observations), store.to_stored_schema(features)


def choose_source(
    read_stored: Callable[[], pd.DataFrame], now: pd.Timestamp, *, off: bool,
    fetcher: Callable[[], pd.DataFrame] | None = None, sleep=time.sleep,
) -> Source:
    """Stored features when they are fresh, else features built in memory."""
    reasons = [f"{WRITES_VARIABLE}=off"] if off else []
    try:
        stored = read_stored()
        newest = stored[TIME_COLUMN].max()
    except Exception as error:
        stored, newest = None, None
        reasons.append(f"stored features not readable ({type(error).__name__})")
    if stored is not None:
        if pd.notna(newest) and now - newest <= MAX_DATA_AGE:
            return Source(stored, reasons=reasons, writes_off=off)
        reasons.append(f"newest stored feature row is {newest:%Y-%m-%d %H:%M} UTC")

    fetcher = fetcher or functools.partial(
        open_meteo.fetch_open_meteo_recent, past_days=PAST_DAYS
    )
    try:
        observations, features = build_in_memory(fetcher, now, sleep)
    except Exception as error:
        # The forecast agent then sees the old features and refuses, as before.
        logger.warning("Features could not be built from Open-Meteo (%s).", type(error).__name__)
        return Source(stored, reasons=reasons, writes_off=off)
    return Source(features, observations, reasons, off)


def adapt(deps: Deps, source: Source) -> Deps:
    """Point the reads of a degraded run at the source that was chosen."""
    if source.observations is not None:
        observations = source.observations

        def read_observations(since: int) -> pd.DataFrame:
            return observations.loc[observations["ts_epoch"] >= since]

        deps.read_observations = read_observations
    if source.degraded:
        # An unreadable log must not stop the forecast.
        deps.read_ledger = _or_empty(deps.read_ledger, "forecast_ledger")
        deps.read_drift_log = _or_empty(deps.read_drift_log, "drift_log")
    return deps


def _or_empty(read, table: str):
    def safe(since: int) -> pd.DataFrame:
        try:
            return read(since)
        except Exception as error:
            logger.warning("Reading %s failed (%s).", table, type(error).__name__)
            return pd.DataFrame(columns=list(logstore.TABLES[table].columns))

    return safe


def drift_run(state: RunState, deps: Deps) -> dict:
    """Data drift as usual. Model drift is skipped: these forecasts are not in the ledger."""
    now = int(deps.now().timestamp())
    features = state.get("features")
    if features is None:
        features = deps.read_features()
    rows = drift_agent.data_rows(features, now)
    for row in rows:
        if row["triggered"]:
            row["action"] = "triggered; degraded mode, no training"
    for column in TARGET_COLUMNS:
        skipped = drift_agent._row(
            now, "model_error_ratio", column, "error_ratio", None,
            drift_config.ERROR_RATIO_LIMITS[column], "not checked",
            # The Drift page shows rows with "not enough data" as not checked.
            "not enough data: skipped in degraded mode",
        )
        skipped["action"] = "skipped: degraded mode"
        rows.append(skipped)
    drift_agent.announce(rows)
    deps.log.add("drift_log", rows)
    return {"drift": rows, "train_needed": False}


def keep_only(name: str, rows: list[dict]) -> bool:
    """FEATURE_STORE_WRITES=off: no attempt, the rows go to logs/ for a later replay."""
    logstore._keep_locally(name, rows)
    return False


def write_once(name: str, rows: list[dict], feature_store) -> bool:
    """One attempt without waits or retries; rows that were not written go to logs/."""
    try:
        group = logstore.open_group(name, feature_store)
        with logstore._quiet():
            executions = group.materialization_job.get_executions()
        if executions and executions[0].final_status == "UNDEFINED":
            raise ingest.IngestionError("a materialization job is still running")
        frame = logstore.to_frame(name, rows)
        frame[TIME_COLUMN] = pd.to_datetime(frame["created_at"], unit="s", utc=True)
        with warnings.catch_warnings(record=True) as caught, logstore._quiet():
            warnings.simplefilter("always")
            store.upsert_rows(logstore._Upsertable(group), frame)
        if any(ingest.SKIPPED_WARNING in str(warning.message) for warning in caught):
            raise ingest.IngestionError("the materialization job was not started")
        return True
    except Exception as error:
        logger.warning("Writing %d row(s) to %s failed (%s).", len(rows), name,
                       type(error).__name__)
    logstore._keep_locally(name, rows)
    return False


def save_for_dashboard(
    folder: Path, log_rows: dict[str, list[dict]], forecast: pd.DataFrame,
    source: Source, now: pd.Timestamp,
) -> None:
    """This run's results as dashboard tables, for the publisher to lay over its export."""
    ledger = pd.DataFrame(log_rows.get("forecast_ledger", []))
    tables = {"forecast": forecast}
    if not ledger.empty:
        tables["forecast_history"] = ledger.loc[ledger["actual_value"].notna()]
    if source.observations is not None:
        newest = source.observations[TIME_COLUMN].max()
        tables["observations"] = source.observations.loc[
            source.observations[TIME_COLUMN] > newest - pd.Timedelta(hours=48)
        ]
    for name, table in LOG_TABLES.items():
        tables[name] = pd.DataFrame(log_rows.get(table, []))

    folder.mkdir(parents=True, exist_ok=True)
    for name, frame in tables.items():
        if not frame.empty:
            view.conform(frame, name, "degraded").to_csv(folder / f"{name}.csv", index=False)
    info = {"generated_at": now.isoformat(timespec="seconds"), "reasons": source.reasons}
    (folder / INFO_FILE).write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")

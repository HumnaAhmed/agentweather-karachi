"""The six log feature groups and writing to them.

Every time column is a bigint of UTC epoch seconds, and so are the key and the
event time: merging rows on a timestamp column failed in Hudi (see
docs/feature_store.md). A failed write never raises; the rows are kept in logs/.
"""

import contextlib
import csv
import io
import logging
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import pandas as pd
from hsfs.feature import Feature

from agentweather import ingest, store
from agentweather.llm.records import CallRecord


logger = logging.getLogger(__name__)

VERSION = 1
UNSENT_DIR = Path(__file__).resolve().parents[2] / "logs"
RETRY_SECONDS = 30.0

_CALL_COLUMNS = {
    "event_id": "bigint", "created_at": "bigint", "agent": "string", "purpose": "string",
    "provider": "string", "model": "string", "prompt": "string", "response": "string",
    "latency_ms": "bigint", "status": "string", "error": "string",
    "http_status": "bigint", "fallback_level": "bigint",
}


@dataclass(frozen=True)
class LogTable:
    key: str
    columns: dict[str, str]
    description: str
    # Decides which version of a row wins when the same key is written again.
    order_by: str = "created_at"


TABLES = {
    "forecast_ledger": LogTable(
        "forecast_id",
        {
            "forecast_id": "bigint", "created_at": "bigint", "updated_at": "bigint",
            "origin_time_utc": "bigint", "target_time_utc": "bigint",
            "horizon_hours": "bigint", "metric": "string", "value": "double",
            "model_name": "string", "model_version": "bigint",
            "actual_value": "double", "abs_error": "double",
        },
        "Every forecast value, and the actual value once it is known.",
        order_by="updated_at",
    ),
    "agent_call_log": LogTable("event_id", _CALL_COLUMNS, "Every LLM attempt."),
    "agent_failure_log": LogTable(
        "event_id", _CALL_COLUMNS, "LLM attempts that failed or fell back to the template."
    ),
    "drift_log": LogTable(
        "event_id",
        {
            "event_id": "bigint", "created_at": "bigint", "kind": "string",
            "metric": "string", "statistic_name": "string", "statistic": "double",
            "threshold": "double", "triggered": "boolean",
            "window_description": "string", "action": "string",
        },
        "Data and model drift checks.",
    ),
    "alert_log": LogTable(
        "event_id",
        {
            "event_id": "bigint", "created_at": "bigint", "metric": "string",
            "level": "string", "hours": "string", "first_hour": "bigint",
            "last_hour": "bigint", "peak_value": "double", "threshold": "double",
            "reason": "string", "message_text": "string",
        },
        "Weather and air-quality alerts.",
    ),
    "weather_report_log": LogTable(
        "event_id",
        {
            "event_id": "bigint", "created_at": "bigint", "text": "string",
            "provider": "string", "model": "string", "fallback_level": "bigint",
            "forecast_origin_time": "bigint",
        },
        "Written weather reports.",
    ),
}


def to_frame(name: str, rows: list[dict]) -> pd.DataFrame:
    """Rows as a frame with the table's columns in order; unnamed columns are empty."""
    table = TABLES[name]
    unknown = sorted({column for row in rows for column in row} - set(table.columns))
    if unknown:
        raise ValueError(f"{name} has no column(s): {', '.join(unknown)}.")
    frame = pd.DataFrame(rows, columns=list(table.columns))
    for column in (table.key, "created_at", table.order_by):
        if frame[column].isna().any():
            raise ValueError(f"{name} rows need {column}.")
    return frame


@contextlib.contextmanager
def _quiet():
    """Hide the client's console output, which includes project details."""
    sink = io.StringIO()
    with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
        yield


def open_group(name: str, feature_store=None):
    """The feature group, created empty first if it does not exist yet."""
    table = TABLES[name]
    features = [Feature(column, kind) for column, kind in table.columns.items()]
    with _quiet():
        feature_store = feature_store or store.login().get_feature_store()
        group = feature_store.get_or_create_feature_group(
            name=name,
            version=VERSION,
            description=table.description,
            primary_key=[table.key],
            event_time="created_at",
            hudi_precombine_key=table.order_by,
            time_travel_format="HUDI",
            online_enabled=False,
            stream=True,
            features=features,
        )
        if group.id is None:
            group.save(features)
    return group


class _Upsertable:
    """Lets ingestion's upsert helper write a table without a timestamp column.

    store.upsert_rows derives ts_epoch from timestamp_utc and checks the frame
    against group.features, so both are offered here and dropped before insert.
    """

    _EXTRA = {"timestamp_utc": "timestamp", "ts_epoch": "bigint"}

    def __init__(self, group):
        self.group = group
        self.features = [*group.features, *(Feature(n, t) for n, t in self._EXTRA.items())]

    @property
    def materialization_job(self):
        return self.group.materialization_job

    def insert(self, frame, **options):
        self.group.insert(frame.drop(columns=list(self._EXTRA)), **options)


def upsert(name: str, group, rows: list[dict], sleep=time.sleep) -> None:
    """Upsert with ingestion's retries and materialization guards. Raises on failure."""
    frame = to_frame(name, rows)
    frame["timestamp_utc"] = pd.to_datetime(frame["created_at"], unit="s", utc=True)
    ingest._upsert_with_retry(
        name, _Upsertable(group), frame, RETRY_SECONDS, sleep,
        ingest.GUARD_TIMEOUT_SECONDS, ingest.GUARD_POLL_SECONDS,
    )


def _keep_locally(name: str, rows: list[dict]) -> None:
    path = UNSENT_DIR / f"{name}_unsent.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(TABLES[name].columns), extrasaction="ignore")
        if new:
            writer.writeheader()
        writer.writerows(rows)


def write_rows(name: str, rows: list[dict], *, group=None, sleep=time.sleep) -> bool:
    """True when the rows were written. Never raises."""
    if not rows:
        return True
    try:
        upsert(name, group or open_group(name), rows, sleep)
        return True
    except Exception as error:
        # Only the class name: client messages can carry hosts and project names.
        logger.warning("Writing %d row(s) to %s failed (%s).", len(rows), name,
                       type(error).__name__)
    try:
        _keep_locally(name, rows)
    except Exception as error:
        logger.warning("Keeping the %s rows locally failed (%s).", name, type(error).__name__)
    return False


class FeatureStoreSink:
    """A call-record sink that writes in one go.

    Each insert waits for a materialization job, which takes minutes, so records
    are collected by write() and sent by flush() at the end of a run.
    """

    def __init__(self, write=write_rows):
        self.pending: list[dict] = []
        self._write = write

    def write(self, record: CallRecord) -> None:
        self.pending.append(asdict(record))

    def flush(self) -> bool:
        rows, self.pending = self.pending, []
        failures = [row for row in rows if row["status"] != "success"]
        calls_written = self._write("agent_call_log", rows)
        failures_written = self._write("agent_failure_log", failures)
        return calls_written and failures_written

"""Data for the dashboard as plain pandas frames. No Streamlit or Plotly here.

Every load function returns the columns listed in COLUMNS, also when there is
nothing to show. frame.attrs holds "source" (which backend), and may hold
"problem" (why nothing could be read) and "missing" (columns the table lacks).
All times are UTC. docs/dashboard.md describes the tables.
"""

import contextlib
import functools
import io
import json
import math
import os
import re
import threading
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

from agentweather.config import TARGET_COLUMNS, TIMEZONE


FEATURE_STORE = "feature_store"
SAMPLE = "sample"
SNAPSHOT = "snapshot"
BACKEND_VARIABLE = "DASHBOARD_BACKEND"

# The snapshot backend reads files written by scripts/export_dashboard_data.py from
# this base: an https address or a local folder.
SNAPSHOT_VARIABLE = "DASHBOARD_SNAPSHOT_URL"
MANIFEST = "manifest.json"
# The same 5 minutes raw.githubusercontent.com lets a file be cached.
SNAPSHOT_CACHE_SECONDS = 300
FETCH_TIMEOUT_SECONDS = 20
# Each export follows a workflow run, and GitHub has left up to 5 hours between
# scheduled ingestion runs, so only a longer gap is flagged.
SNAPSHOT_OLD_AFTER_HOURS = 8

# The same categories as agentweather.eda, which the hosted app cannot import
# because it needs statsmodels. Upper bounds, applied after rounding.
AQI_CATEGORIES = (
    (50, "Good"),
    (100, "Moderate"),
    (150, "Unhealthy for Sensitive Groups"),
    (200, "Unhealthy"),
    (300, "Very Unhealthy"),
    (np.inf, "Hazardous"),
)
UV_CATEGORIES = (
    (2, "Low"),
    (5, "Moderate"),
    (7, "High"),
    (10, "Very High"),
    (np.inf, "Extreme"),
)

# Ingestion is meant to run hourly, so three hours means runs have been missed.
STALE_AFTER_HOURS = 3
# The agents run every 3 hours and GitHub can delay a run, so a forecast is called
# old only after this many hours.
FORECAST_OLD_AFTER_HOURS = 8
# Past forecasts are compared with actuals over this many hours, and only shown
# for a metric once at least MIN_COMPARED_HOURS of them have an actual value.
HISTORY_HOURS = 48
MIN_COMPARED_HOURS = 6

COLUMNS = {
    "forecast": [
        "target_time_utc", "metric", "value", "model_name", "model_version",
        "origin_time_utc",
    ],
    "observations": ["timestamp_utc", *TARGET_COLUMNS],
    "alerts": ["created_at", "level", "metric", "hours", "reason", "message_text"],
    "weather_report": [
        "text", "created_at", "provider", "model", "fallback_level", "forecast_origin_time",
    ],
    "agent_calls": [
        "created_at", "agent", "provider", "model", "latency_ms", "status",
        "fallback_level",
    ],
    "failed_calls": [
        "created_at", "agent", "provider", "model", "status", "error", "fallback_level",
    ],
    "drift_events": [
        "created_at", "kind", "metric", "statistic_name", "statistic", "threshold",
        "triggered", "window_description", "action",
    ],
    # The ledger rows that have an actual value, to compare past forecasts with it.
    "forecast_history": [
        "target_time_utc", "metric", "value", "actual_value", "horizon_hours",
        "origin_time_utc", "model_name", "model_version",
    ],
    # Columns as listed in docs/explainability.md.
    "explanations": [
        "metric", "model_name", "model_version", "method", "scope", "feature",
        "importance", "rank", "origin_time", "sample_size", "fit_score", "unit",
        "created_at",
    ],
    "model_table": [
        "target", "model_name", "model_version", "family", "rmse", "mae", "r2",
        "baseline_rmse", "baseline_mae", "baseline_r2",
    ],
}

# Snapshots exported before this column was added do not have it; not a fault.
OPTIONAL_COLUMNS = ("message_text",)

# Feature group and version per frame. The model table comes from the Model
# Registry. alert_log and weather_report_log are assumed names.
GROUPS = {
    "forecast": ("forecast_ledger", 1),
    "observations": ("karachi_observations", 2),
    "alerts": ("alert_log", 1),
    "weather_report": ("weather_report_log", 1),
    "agent_calls": ("agent_call_log", 1),
    "failed_calls": ("agent_failure_log", 1),
    "drift_events": ("drift_log", 1),
    "forecast_history": ("forecast_ledger", 1),
    "explanations": ("explanations", 1),
}

# created_at of the one test row in each log group (1 January 2000 UTC), written
# by scripts/create_log_tables.py. The rows cannot be deleted without Spark.
TEST_ROW_CREATED_AT = 946684800

# Other names a stored column may have.
ALIASES = {"created_at": ("timestamp_utc", "ts_epoch")}
TIME_COLUMNS = (
    "target_time_utc", "origin_time_utc", "timestamp_utc", "created_at", "origin_time",
    "forecast_origin_time",
)
BOOLEAN_COLUMNS = ("triggered",)
NUMBER_COLUMNS = (
    "value", "latency_ms", "fallback_level", "statistic", "threshold",
    "model_version", "rmse", "mae", "r2", "baseline_rmse", "baseline_mae",
    "baseline_r2", "actual_value", "horizon_hours", "importance", "rank", "sample_size",
    "fit_score", *(column for column in TARGET_COLUMNS),
)

# generate() records one row per attempt. Each call ends in exactly one delivered
# row (success or the template); attempts that failed before it are "failed".
DELIVERED = ("success", "fallback_template")

COMPASS = (
    "N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
    "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW",
)

EDA_OTHER = "across metrics"

# Seen on 20 December 2026: reads that failed once and worked on the next try.
READ_ATTEMPTS = 2
# One read at a time: viewers share the login, and hiding output is process-wide.
_READ_LOCK = threading.Lock()


def requested_backend(env=None) -> str:
    env = os.environ if env is None else env
    name = env.get(BACKEND_VARIABLE, "").strip().lower() or FEATURE_STORE
    if name not in (FEATURE_STORE, SAMPLE, SNAPSHOT):
        raise ValueError(f"{BACKEND_VARIABLE} must be {FEATURE_STORE}, {SNAPSHOT} or {SAMPLE}.")
    return name


def _utc(values: pd.Series) -> pd.Series:
    """Times stored as epoch seconds, datetimes or ISO text, as UTC."""
    if pd.api.types.is_numeric_dtype(values):
        return pd.to_datetime(values, unit="s", utc=True)
    return pd.to_datetime(values, utc=True, errors="coerce", format="ISO8601")


def conform(raw: pd.DataFrame | None, name: str, source: str) -> pd.DataFrame:
    """A frame with exactly the documented columns and types."""
    columns = COLUMNS[name]
    raw = pd.DataFrame() if raw is None else raw.reset_index(drop=True)
    result = pd.DataFrame(index=raw.index)
    missing = []
    for column in columns:
        found = [c for c in (column, *ALIASES.get(column, ())) if c in raw.columns]
        if found:
            result[column] = raw[found[0]]
        else:
            result[column] = pd.Series(index=raw.index, dtype="object")
            if column not in OPTIONAL_COLUMNS:
                missing.append(column)
        if column in TIME_COLUMNS:
            result[column] = _utc(result[column])
        elif column in NUMBER_COLUMNS:
            result[column] = pd.to_numeric(result[column], errors="coerce")
        elif column in BOOLEAN_COLUMNS:
            result[column] = result[column].astype("boolean")
    result.attrs["source"] = source
    if missing and len(raw):
        result.attrs["missing"] = missing
    return result


@functools.lru_cache(maxsize=1)
def _project():
    # Imported here so the sample backend never loads Hopsworks or credentials.
    from agentweather.store import login

    with _quiet():
        return login()


@contextlib.contextmanager
def _quiet():
    """Hide the client's console output, which includes project details."""
    sink = io.StringIO()
    with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
        yield


def _read_group(name: str) -> pd.DataFrame | None:
    """The whole feature group, or None when it does not exist."""
    group_name, version = GROUPS[name]
    with _quiet():
        group = _project().get_feature_store().get_feature_group(
            group_name, version=version
        )
        if group is None:
            return None
        if name == "observations":
            return group.select(COLUMNS[name]).read(dataframe_type="pandas")
        return without_test_rows(group.read(dataframe_type="pandas"))


def without_test_rows(raw: pd.DataFrame) -> pd.DataFrame:
    """A log table as stored, minus its test row."""
    if "created_at" not in raw.columns:
        return raw
    return raw.loc[raw["created_at"] != TEST_ROW_CREATED_AT]


def _from_feature_store(name: str, read) -> pd.DataFrame:
    """read() as a documented frame, or an empty one that names the error type."""
    for attempt in range(READ_ATTEMPTS):
        try:
            with _READ_LOCK:
                return conform(read(), name, FEATURE_STORE)
        except Exception as error:
            # Only the type: client messages can carry hosts and project names.
            problem = type(error).__name__
    result = conform(None, name, FEATURE_STORE)
    result.attrs["problem"] = problem
    return result


def snapshot_location(env=None) -> str:
    env = os.environ if env is None else env
    return env.get(SNAPSHOT_VARIABLE, "").strip()


def _snapshot_text(filename: str) -> str:
    base = snapshot_location()
    if not base:
        raise LookupError(f"{SNAPSHOT_VARIABLE} is not set")
    if base.startswith(("https://", "http://")):
        address = f"{base.rstrip('/')}/{filename}"
        with urllib.request.urlopen(address, timeout=FETCH_TIMEOUT_SECONDS) as response:
            return response.read().decode("utf-8")
    return (Path(base) / filename).read_text(encoding="utf-8")


def load_manifest() -> dict:
    """When the snapshot was exported; raises when it cannot be fetched."""
    return json.loads(_snapshot_text(MANIFEST))


def parse_csv(text: str, name: str) -> pd.DataFrame:
    """One snapshot CSV file as its documented frame."""
    # Only an empty field is missing, so that "none" stays a word. Numbers are
    # parsed exactly; text is kept as text.
    raw = pd.read_csv(
        io.StringIO(text),
        dtype={column: str for column in COLUMNS[name] if column not in NUMBER_COLUMNS},
        keep_default_na=False, na_values=[""], float_precision="round_trip",
    )
    for column in BOOLEAN_COLUMNS:
        if column in raw:
            raw[column] = raw[column].map({"True": True, "False": False})
    return conform(raw, name, SNAPSHOT)


def _from_snapshot(name: str) -> pd.DataFrame:
    try:
        return parse_csv(_snapshot_text(f"{name}.csv"), name)
    except Exception as error:
        result = conform(None, name, SNAPSHOT)
        reason = str(error) if isinstance(error, LookupError) else type(error).__name__
        result.attrs["problem"] = f"could not fetch {name}.csv: {reason}"
        return result


def _load(name: str, backend: str | None) -> pd.DataFrame:
    backend = backend or requested_backend()
    if backend == SAMPLE:
        return conform(sample_frame(name), name, SAMPLE)
    if backend == SNAPSHOT:
        return _from_snapshot(name)
    return _from_feature_store(name, lambda: _read_group(name))


def _ordered(frame: pd.DataFrame, by: list[str], ascending: bool = True) -> pd.DataFrame:
    result = frame.sort_values(by, ascending=ascending, kind="stable")
    result = result.reset_index(drop=True)
    result.attrs = frame.attrs
    return result


def latest_forecast(frame: pd.DataFrame) -> pd.DataFrame:
    """For each metric, the hours of its newest forecast only."""
    newest = frame.groupby("metric")["origin_time_utc"].transform("max")
    result = frame.loc[frame["origin_time_utc"] == newest]
    result = result.drop_duplicates(["metric", "target_time_utc"], keep="last")
    result.attrs = frame.attrs
    return _ordered(result, ["metric", "target_time_utc"])


def load_forecast(backend: str | None = None) -> pd.DataFrame:
    return latest_forecast(_load("forecast", backend))


def load_recent_observations(hours: int = 48, backend: str | None = None) -> pd.DataFrame:
    """The last ``hours`` hours up to the newest row, however old that row is."""
    frame = _ordered(_load("observations", backend), ["timestamp_utc"])
    if frame.empty:
        return frame
    cutoff = frame["timestamp_utc"].max() - pd.Timedelta(hours=hours)
    result = frame.loc[frame["timestamp_utc"] > cutoff].reset_index(drop=True)
    result.attrs = frame.attrs
    return result


def load_alerts(backend: str | None = None) -> pd.DataFrame:
    return _ordered(_load("alerts", backend), ["created_at"], ascending=False)


def load_weather_report(backend: str | None = None) -> pd.DataFrame:
    """The newest report only."""
    frame = _ordered(_load("weather_report", backend), ["created_at"], ascending=False)
    result = frame.head(1)
    result.attrs = frame.attrs
    return result


def load_agent_calls(backend: str | None = None) -> pd.DataFrame:
    return _ordered(_load("agent_calls", backend), ["created_at"], ascending=False)


def load_failed_calls(backend: str | None = None) -> pd.DataFrame:
    return _ordered(_load("failed_calls", backend), ["created_at"], ascending=False)


def load_drift_events(backend: str | None = None) -> pd.DataFrame:
    return _ordered(_load("drift_events", backend), ["created_at"], ascending=False)


def _registry_rows() -> pd.DataFrame:
    """The newest registered version of each target, from its stored metrics."""
    rows = []
    with _quiet():
        registry = _project().get_model_registry()
        for target in TARGET_COLUMNS:
            name = f"karachi_{target}"
            models = registry.get_models(name)
            if not models:
                continue
            model = max(models, key=lambda item: item.version)
            family = re.search(r"family (\w+)", model.description or "")
            rows.append(
                {
                    "target": target,
                    "model_name": name,
                    "model_version": model.version,
                    "family": family.group(1) if family else None,
                    **(model.training_metrics or {}),
                    # Not shown by the pages; the snapshot export keeps it.
                    "created": getattr(model, "created", None),
                }
            )
    # A metric the registry has no value for is left out there, not an error.
    return pd.DataFrame(rows).reindex(columns=[*COLUMNS["model_table"], "created"])


def load_forecast_history(backend: str | None = None) -> pd.DataFrame:
    """Ledger rows of every origin whose actual value is known, oldest target first."""
    frame = _load("forecast_history", backend)
    result = frame.loc[frame["actual_value"].notna()]
    result.attrs = frame.attrs
    return _ordered(result, ["target_time_utc", "metric"])


def load_explanations(backend: str | None = None) -> pd.DataFrame:
    """The newest set of rows for each metric and method (see latest_explanations)."""
    return latest_explanations(_load("explanations", backend))


def latest_explanations(frame: pd.DataFrame) -> pd.DataFrame:
    """For each metric and method, the rows of its newest origin, ordered by rank."""
    newest = frame.groupby(["metric", "method"])["origin_time"].transform("max")
    result = frame.loc[frame["origin_time"] == newest]
    # A rerun for the same origin replaces rows; if copies remain keep the last.
    result = result.sort_values("created_at").drop_duplicates(
        ["metric", "method", "feature"], keep="last"
    )
    result.attrs = frame.attrs
    return _ordered(result, ["metric", "method", "rank"])


def load_model_table(backend: str | None = None) -> pd.DataFrame:
    backend = backend or requested_backend()
    if backend == SAMPLE:
        return conform(sample_frame("model_table"), "model_table", SAMPLE)
    if backend == SNAPSHOT:
        return _from_snapshot("model_table")
    return _from_feature_store("model_table", _registry_rows)


def sample_frame(name: str, now: pd.Timestamp | None = None) -> pd.DataFrame:
    """Small artificial data: smooth made-up curves and messages marked SAMPLE."""
    now = pd.Timestamp.now(tz="UTC") if now is None else now
    hour = now.floor("h")

    def wave(times, low: float, high: float) -> np.ndarray:
        position = np.sin(2 * math.pi * (times.hour.to_numpy() / 24))
        return low + (high - low) * (position + 1) / 2

    ranges = {
        "aqi": (40, 170), "temperature_c": (18, 32), "precip_mm": (0, 1),
        "precip_prob": (0, 60), "humidity_pct": (35, 80), "uv_index": (0, 9),
        "wind_speed": (1, 5), "wind_dir": (200, 290),
    }
    if name == "forecast":
        times = pd.date_range(hour, periods=24, freq="h")
        return pd.concat(
            [
                pd.DataFrame(
                    {
                        "target_time_utc": times,
                        "metric": metric,
                        "value": wave(times, *ranges[metric]).round(2),
                        "model_name": "sample_model",
                        "model_version": 0,
                        "origin_time_utc": times - pd.Timedelta(hours=24),
                    }
                )
                for metric in TARGET_COLUMNS
            ],
            ignore_index=True,
        ).assign(origin_time_utc=hour - pd.Timedelta(hours=1))
    if name == "observations":
        times = pd.date_range(end=hour - pd.Timedelta(hours=1), periods=48, freq="h")
        values = {metric: wave(times, *ranges[metric]).round(2) for metric in TARGET_COLUMNS}
        return pd.DataFrame({"timestamp_utc": times, **values})

    def ago(*minutes):
        return [now - pd.Timedelta(minutes=value) for value in minutes]

    if name == "forecast_history":
        times = pd.date_range(end=hour - pd.Timedelta(hours=1), periods=HISTORY_HOURS, freq="h")
        frames = []
        for number, metric in enumerate(TARGET_COLUMNS):
            actual = wave(times, *ranges[metric])
            span = ranges[metric][1] - ranges[metric][0]
            # A made-up miss that changes from hour to hour.
            miss = span * 0.08 * np.sin(np.arange(len(times)) / 3 + number)
            frames.append(pd.DataFrame({
                "target_time_utc": times, "metric": metric,
                "value": (actual + miss).round(2), "actual_value": actual.round(2),
                "horizon_hours": 24, "origin_time_utc": times - pd.Timedelta(hours=24),
                "model_name": "sample_model", "model_version": 0,
            }))
        return pd.concat(frames, ignore_index=True)
    if name == "explanations":
        return _sample_explanations(hour)
    if name == "alerts":
        return pd.DataFrame(
            {
                "created_at": ago(20, 45),
                "level": ["warning", "info"],
                "metric": ["aqi", "uv_index"],
                "hours": ["SAMPLE 18:00 to 22:00", "SAMPLE 11:00 to 14:00"],
                "reason": ["SAMPLE: AQI above 150", "SAMPLE: UV index 8 or more"],
                "message_text": [
                    "Public: SAMPLE: limit hard exertion outdoors.\n"
                    "Sensitive groups: SAMPLE: reduce time outdoors.\n"
                    "Outdoor workers: SAMPLE: take more breaks.",
                    "Public: SAMPLE: use shade around midday.\n"
                    "Sensitive groups: SAMPLE: avoid the midday sun.\n"
                    "Outdoor workers: SAMPLE: cover up and rest in the shade.",
                ],
            }
        )
    if name == "weather_report":
        return pd.DataFrame(
            {
                "text": [
                    "SAMPLE REPORT. This text is made up to show the layout. "
                    "It does not describe the weather in Karachi."
                ],
                "created_at": ago(30),
                "provider": ["sample-provider"],
                "model": ["sample-llm"],
                "fallback_level": [1],
                "forecast_origin_time": [hour - pd.Timedelta(hours=1)],
            }
        )
    if name == "agent_calls":
        return pd.DataFrame(
            {
                "created_at": ago(1, 3, 5, 6),
                "agent": ["sample-reporter", "sample-alerter", "sample-reporter",
                          "sample-reporter"],
                "provider": ["sample-provider"] * 4,
                "model": ["sample-llm"] * 4,
                "latency_ms": [900, 450, 1200, 20000],
                "status": ["success", "success", "success", "failed"],
                "fallback_level": [0, 0, 1, 0],
            }
        )
    if name == "failed_calls":
        return pd.DataFrame(
            {
                "created_at": ago(6),
                "agent": ["sample-reporter"],
                "provider": ["sample-provider"],
                "model": ["sample-llm"],
                "status": ["failed"],
                "error": ["SAMPLE: request timed out"],
                "fallback_level": [0],
            }
        )
    if name == "drift_events":
        return pd.DataFrame(
            {
                "created_at": ago(90, 90, 90),
                "kind": ["data_psi", "data_ks", "model_error_ratio"],
                "metric": ["humidity_pct", "humidity_pct", "aqi"],
                "statistic_name": ["psi", "ks", "error_ratio"],
                "statistic": [3.9, 0.2, np.nan],
                "threshold": [3.853, 0.675, 1.959],
                "triggered": [True, False, False],
                "window_description": [
                    "SAMPLE recent 168 h vs the 168 h before",
                    "SAMPLE recent 168 h vs the 168 h before",
                    "SAMPLE last 168 h of ledger rows with actuals; "
                    "not enough data: 5 of 24 hours with actuals",
                ],
                "action": ["SAMPLE: train_requested", "none", "none"],
            }
        )
    if name == "model_table":
        count = len(TARGET_COLUMNS)
        return pd.DataFrame(
            {
                "target": list(TARGET_COLUMNS),
                "model_name": ["sample_model"] * count,
                "model_version": [0] * count,
                "family": ["sample"] * count,
                "rmse": [1.0] * count,
                "mae": [0.8] * count,
                "r2": [0.5] * count,
                "baseline_rmse": [1.2] * count,
                "baseline_mae": [1.0] * count,
                "baseline_r2": [0.3] * count,
            }
        )
    raise KeyError(name)


SAMPLE_UNITS = {
    "aqi": "US AQI", "temperature_c": "C", "precip_mm": "mm", "precip_prob": "%",
    "humidity_pct": "%", "uv_index": "UV index", "wind_speed": "m/s", "wind_dir": "sin/cos",
}


def _sample_explanations(hour: pd.Timestamp) -> pd.DataFrame:
    """Made-up importances with invented input names, in the shape of the real table."""
    methods = {metric: [("shap", "global", SAMPLE_UNITS[metric]), ("lime", "local", SAMPLE_UNITS[metric])]
               for metric in TARGET_COLUMNS}
    methods["precip_mm"] = [
        ("shap_wet_probability", "global", "probability"),
        ("shap_wet_amount", "global", "mm"),
        ("lime_wet_probability", "local", "probability"),
    ]
    methods["wind_dir"] = [("shap", "global", "sin/cos"), ("lime_sin", "local", "sin/cos"),
                           ("lime_cos", "local", "sin/cos")]
    rows = []
    for number, (metric, found) in enumerate(methods.items()):
        for method, scope, unit in found:
            for rank in range(1, 21):
                size = 1.0 / rank
                rows.append({
                    "metric": metric, "model_name": f"karachi_{metric}", "model_version": 0,
                    "method": method, "scope": scope, "feature": f"SAMPLE input {rank}",
                    "importance": size * (1 if scope == "global" or rank % 2 else -1),
                    "rank": rank, "origin_time": hour - pd.Timedelta(hours=1),
                    "sample_size": 168 if scope == "global" else 1,
                    # One low fit, so the warning can be seen on sample data.
                    "fit_score": np.nan if scope == "global" else (0.4 if number == 2 else 0.9),
                    "unit": unit, "created_at": hour,
                })
    return pd.DataFrame(rows)


def _category(value, categories) -> str | None:
    if value is None or pd.isna(value):
        return None
    # Halves round up; Python's round() would send 50.5 down to 50.
    whole = math.floor(float(value) + 0.5)
    if whole < 0:
        return None
    return next(label for upper, label in categories if whole <= upper)


def aqi_category(value) -> str | None:
    return _category(value, AQI_CATEGORIES)


def uv_category(value) -> str | None:
    return _category(value, UV_CATEGORIES)


def compass_name(degrees) -> str | None:
    """16-point name of the direction the wind comes from."""
    if degrees is None or pd.isna(degrees):
        return None
    return COMPASS[math.floor((float(degrees) % 360) / 22.5 + 0.5) % 16]


def circular_mean(degrees: pd.Series) -> float | None:
    """Mean direction; None without values or when they cancel out."""
    radians = np.radians(pd.Series(degrees).dropna().astype(float))
    if radians.empty:
        return None
    sine, cosine = np.sin(radians).mean(), np.cos(radians).mean()
    if math.hypot(sine, cosine) < 1e-9:
        return None
    return float(np.degrees(np.arctan2(sine, cosine)) % 360)


def arrow_angle(degrees) -> float:
    """Where the wind blows to, clockwise from north, for drawing an arrow."""
    return (float(degrees) + 180) % 360


def rain_wording(amount_mm, probability_pct) -> str:
    """Words for one hour. The limits are this project's choice, not a standard."""
    amount = None if amount_mm is None or pd.isna(amount_mm) else float(amount_mm)
    chance = None if probability_pct is None or pd.isna(probability_pct) else float(probability_pct)
    if amount is None and chance is None:
        return "No rain data"
    if amount is None or amount < 0.1:
        if chance is None or chance < 20:
            return "No rain expected"
        return "Small chance of rain" if chance < 50 else "Rain possible"
    if amount < 2.5:
        strength = "light"
    elif amount < 7.6:
        strength = "moderate"
    else:
        strength = "heavy"
    if chance is not None and chance < 50:
        return f"Chance of {strength} rain"
    return f"{strength.capitalize()} rain likely"


def to_local(times):
    """UTC timestamps, one or a Series, as Asia/Karachi time."""
    if isinstance(times, pd.Series):
        return pd.to_datetime(times, utc=True).dt.tz_convert(TIMEZONE)
    stamp = pd.Timestamp(times)
    if stamp.tzinfo is None:
        stamp = stamp.tz_localize("UTC")
    return stamp.tz_convert(TIMEZONE)


def age_hours(times: pd.Series, now: pd.Timestamp | None = None) -> float | None:
    """Hours since the newest timestamp, or None when there is none."""
    newest = pd.to_datetime(times, utc=True).max()
    if pd.isna(newest):
        return None
    now = pd.Timestamp.now(tz="UTC") if now is None else now
    return float((now - newest) / pd.Timedelta(hours=1))


def is_stale(age: float | None, limit: float = STALE_AFTER_HOURS) -> bool:
    return age is not None and age > limit


def current_alerts(alerts: pd.DataFrame, now: pd.Timestamp | None = None,
                   hours: int = 24) -> pd.DataFrame:
    """Alerts raised in the last ``hours`` hours."""
    now = pd.Timestamp.now(tz="UTC") if now is None else now
    return alerts.loc[alerts["created_at"] > now - pd.Timedelta(hours=hours)]


def _today(frame: pd.DataFrame, now: pd.Timestamp) -> pd.DataFrame:
    return frame.loc[to_local(frame["created_at"]).dt.date == to_local(now).date()]


def delivered_answers(calls: pd.DataFrame) -> pd.DataFrame:
    """The rows whose answer (or template text) was actually used: one per call."""
    return calls.loc[calls["status"].isin(DELIVERED)]


def call_counts(calls: pd.DataFrame, failures: pd.DataFrame,
                now: pd.Timestamp | None = None) -> dict:
    """Counts for the current Karachi day.

    A fallback is a delivered answer from fallback level 1 or higher, the
    template included. A failed attempt is never counted as a fallback.
    """
    now = pd.Timestamp.now(tz="UTC") if now is None else now
    answers = _today(delivered_answers(calls), now)
    share = float((answers["fallback_level"] > 0).mean()) if len(answers) else None
    return {
        "calls": len(answers),
        "failed_attempts": len(_today(failures.loc[failures["status"] == "failed"], now)),
        "fallbacks": int((answers["fallback_level"] > 0).sum()),
        "fallback_share": share,
    }


def failed_or_fallback(calls: pd.DataFrame, failures: pd.DataFrame) -> pd.DataFrame:
    """Failed attempts and delivered fallback answers, newest first."""
    failed = failures.loc[failures["status"] == "failed"].assign(outcome="failed")
    answers = delivered_answers(calls)
    fallbacks = answers.loc[answers["fallback_level"] > 0].assign(outcome="fallback", error=None)
    columns = ["created_at", "agent", "provider", "model", "outcome", "error", "fallback_level"]
    parts = [part[columns] for part in (failed, fallbacks) if len(part)]
    if not parts:
        return pd.DataFrame(columns=columns)
    combined = pd.concat(parts, ignore_index=True)
    return combined.sort_values("created_at", ascending=False).reset_index(drop=True)


def eda_sections(text: str) -> dict[str, str]:
    """The "## heading" sections of docs/eda_findings.md, keyed by lower-case heading."""
    sections = {}
    for block in re.split(r"^## ", text, flags=re.MULTILINE)[1:]:
        heading, _, body = block.partition("\n")
        sections[heading.strip().lower()] = body.strip()
    return sections


def eda_figures(folder: Path) -> dict[str, list[Path]]:
    """The PNG files grouped by the metric their name starts with."""
    groups = {metric: [] for metric in (*TARGET_COLUMNS, EDA_OTHER)}
    for path in sorted(Path(folder).glob("*.png")):
        metric = next(
            (name for name in TARGET_COLUMNS if path.name.startswith(f"{name}_")),
            EDA_OTHER,
        )
        groups[metric].append(path)
    return {metric: paths for metric, paths in groups.items() if paths}


def forecast_table(forecast: pd.DataFrame) -> pd.DataFrame:
    """One row per target hour (Karachi time), with words for AQI, UV, rain and wind."""
    values = forecast.pivot_table(
        index="target_time_utc", columns="metric", values="value", aggfunc="last"
    )
    values = values.reindex(columns=list(TARGET_COLUMNS))
    table = values.round(2)
    table.columns.name = None
    table["aqi_category"] = values["aqi"].map(aqi_category)
    table["uv_category"] = values["uv_index"].map(uv_category)
    table["rain"] = [
        rain_wording(amount, chance)
        for amount, chance in zip(values["precip_mm"], values["precip_prob"])
    ]
    table["wind_from"] = values["wind_dir"].map(compass_name)
    table.insert(0, "local_time", to_local(values.index.to_series()).dt.strftime("%a %d %b %H:%M"))
    order = [
        "local_time", "aqi", "aqi_category", "temperature_c", "rain", "precip_mm",
        "precip_prob", "humidity_pct", "uv_index", "uv_category", "wind_speed",
        "wind_from", "wind_dir",
    ]
    return table[order].reset_index(drop=True)


def rmse_improvement(model_table: pd.DataFrame) -> pd.Series:
    """Percent by which each champion's RMSE is below the baseline's, by target."""
    rows = model_table.set_index("target")
    baseline = rows["baseline_rmse"].where(rows["baseline_rmse"] > 0)
    return ((1 - rows["rmse"] / baseline) * 100).dropna()


def ago_text(hours: float | None) -> str:
    """"3 hours ago" for an age in hours."""
    if hours is None or pd.isna(hours):
        return "age unknown"
    if hours < 1:
        return "less than an hour ago"
    whole = int(round(hours))
    return f"{whole} hour{'s' if whole != 1 else ''} ago"


def is_old_forecast(age: float | None, limit: float = FORECAST_OLD_AFTER_HOURS) -> bool:
    return age is not None and age > limit


def circular_error(forecast: pd.Series, actual: pd.Series) -> pd.Series:
    """Forecast minus actual direction in degrees, from -180 to 180."""
    return (forecast - actual + 180) % 360 - 180


def compared_with_actuals(history: pd.DataFrame, hours: int = HISTORY_HOURS) -> pd.DataFrame:
    """One forecast per metric and hour with its actual, for the last ``hours`` hours.

    The window ends at the newest hour that has an actual. Several origins can
    forecast the same hour; the newest origin (the shortest lead) is kept.
    """
    rows = history.loc[history["actual_value"].notna()]
    if rows.empty:
        return rows.assign(error=pd.Series(dtype="float64"), abs_error=pd.Series(dtype="float64"))
    cutoff = rows["target_time_utc"].max() - pd.Timedelta(hours=hours)
    rows = rows.loc[rows["target_time_utc"] > cutoff]
    rows = rows.sort_values(["metric", "target_time_utc", "origin_time_utc"])
    rows = rows.drop_duplicates(["metric", "target_time_utc"], keep="last")
    error = rows["value"] - rows["actual_value"]
    wind = rows["metric"] == "wind_dir"
    error = error.where(~wind, circular_error(rows["value"], rows["actual_value"]))
    return rows.assign(error=error, abs_error=error.abs()).reset_index(drop=True)


def comparison_summary(compared: pd.DataFrame) -> pd.DataFrame:
    """Per metric: hours compared and the mean absolute error (circular for wind_dir)."""
    table = compared.groupby("metric").agg(
        hours=("abs_error", "size"), mean_abs_error=("abs_error", "mean"),
    )
    return table.reindex([m for m in TARGET_COLUMNS if m in table.index]).round(2)


def newest_drift_run(events: pd.DataFrame) -> pd.DataFrame:
    """The rows of the most recent drift check (they share one created_at)."""
    if events.empty:
        return events
    newest = events["created_at"].max()
    return events.loc[events["created_at"] == newest]


def not_enough_data(events: pd.DataFrame) -> pd.Series:
    """Rows the agent skipped because the data was too short; they have no statistic."""
    return events["window_description"].fillna("").str.contains("not enough data", case=False)


def needed_amount(text: str) -> str | None:
    """"24 hours with actuals" from "not enough data: 19 of 24 hours with actuals"."""
    found = re.search(r"not enough data: (\d+) of (\d+) ([\w ]+)", text or "", re.IGNORECASE)
    return f"{found.group(2)} {found.group(3).strip()}" if found else None

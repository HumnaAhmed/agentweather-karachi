"""Data for the dashboard as plain pandas frames. No Streamlit or Plotly here.

Every load function returns the columns listed in COLUMNS, also when there is
nothing to show. frame.attrs holds "source" (which backend), and may hold
"problem" (why nothing could be read) and "missing" (columns the table lacks).
All times are UTC. docs/dashboard.md describes the tables.
"""

import contextlib
import functools
import io
import math
import os
import re
import threading
from pathlib import Path

import numpy as np
import pandas as pd

from agentweather.config import TARGET_COLUMNS, TIMEZONE
from agentweather.eda import AQI_CATEGORIES, UV_CATEGORIES


FEATURE_STORE = "feature_store"
SAMPLE = "sample"
BACKEND_VARIABLE = "DASHBOARD_BACKEND"

# Ingestion is meant to run hourly, so three hours means runs have been missed.
STALE_AFTER_HOURS = 3

COLUMNS = {
    "forecast": [
        "target_time_utc", "metric", "value", "model_name", "model_version",
        "origin_time_utc",
    ],
    "observations": ["timestamp_utc", *TARGET_COLUMNS],
    "alerts": ["created_at", "level", "metric", "hours", "reason"],
    "weather_report": ["text", "created_at", "provider", "fallback_level"],
    "agent_calls": [
        "created_at", "agent", "provider", "model", "latency_ms", "status",
        "fallback_level",
    ],
    "failed_calls": [
        "created_at", "agent", "provider", "model", "status", "error", "fallback_level",
    ],
    "drift_events": [
        "created_at", "kind", "metric", "statistic", "threshold", "action",
    ],
    "model_table": [
        "target", "model_name", "model_version", "family", "rmse", "mae", "r2",
        "baseline_rmse", "baseline_mae", "baseline_r2",
    ],
}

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
}

# created_at of the one test row in each log group (1 January 2000 UTC), written
# by scripts/create_log_tables.py. The rows cannot be deleted without Spark.
TEST_ROW_CREATED_AT = 946684800

# Other names a stored column may have.
ALIASES = {"created_at": ("timestamp_utc", "ts_epoch")}
TIME_COLUMNS = ("target_time_utc", "origin_time_utc", "timestamp_utc", "created_at")
NUMBER_COLUMNS = (
    "value", "latency_ms", "fallback_level", "statistic", "threshold",
    "model_version", "rmse", "mae", "r2", "baseline_rmse", "baseline_mae",
    "baseline_r2", *(column for column in TARGET_COLUMNS),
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
    if name not in (FEATURE_STORE, SAMPLE):
        raise ValueError(f"{BACKEND_VARIABLE} must be {FEATURE_STORE} or {SAMPLE}.")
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
            missing.append(column)
        if column in TIME_COLUMNS:
            result[column] = _utc(result[column])
        elif column in NUMBER_COLUMNS:
            result[column] = pd.to_numeric(result[column], errors="coerce")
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


def _load(name: str, backend: str | None) -> pd.DataFrame:
    backend = backend or requested_backend()
    if backend == SAMPLE:
        return conform(sample_frame(name), name, SAMPLE)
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
                }
            )
    # A metric the registry has no value for is left out there, not an error.
    return pd.DataFrame(rows).reindex(columns=COLUMNS["model_table"])


def load_model_table(backend: str | None = None) -> pd.DataFrame:
    backend = backend or requested_backend()
    if backend == SAMPLE:
        return conform(sample_frame("model_table"), "model_table", SAMPLE)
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

    if name == "alerts":
        return pd.DataFrame(
            {
                "created_at": ago(20, 45),
                "level": ["warning", "info"],
                "metric": ["aqi", "uv_index"],
                "hours": ["SAMPLE 18:00 to 22:00", "SAMPLE 11:00 to 14:00"],
                "reason": ["SAMPLE: AQI above 150", "SAMPLE: UV index 8 or more"],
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
                "fallback_level": [1],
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
                "created_at": ago(90),
                "kind": ["sample data drift"],
                "metric": ["humidity_pct"],
                "statistic": [0.31],
                "threshold": [0.2],
                "action": ["SAMPLE: retrain requested"],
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

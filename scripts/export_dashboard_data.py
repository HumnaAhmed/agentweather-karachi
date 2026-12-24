"""Write the data the public dashboard needs into small CSV files.

It reads the Feature Store and the Model Registry and writes nothing to them.
The deployed dashboard reads these files (DASHBOARD_BACKEND=snapshot), so no
Hopsworks key is needed where it is hosted. See docs/deployment.md.

    python scripts/export_dashboard_data.py --out <folder>
        [--previous <published snapshot>] [--overlay <degraded run results>]

With --previous or --overlay, rows from those folders are merged in so that
newer data is never replaced by older (docs/degraded_mode.md).
"""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pandas as pd

from agentweather import dashboard_data as data


# What the pages show, measured back from the newest row of each table.
OBSERVATION_HOURS = 48   # Home and Forecast
ALERT_DAYS = 7           # Agent activity shows 24 hours
CALL_DAYS = 7            # Agent activity counts today
SHOWN_ROWS = 50          # rows in each Agent activity table
DRIFT_DAYS = 30          # Drift; triggered rows are kept whatever their age
# Forecast: the newest forecast per metric. Past forecasts: data.HISTORY_HOURS.
# Weather report: the newest one. Explanations: the newest set.

MAX_TOTAL_BYTES = 2_000_000
# Written by agents/degraded.py, which is not imported: it needs the agents group.
DEGRADED_FILE = "degraded.json"

SECRET_PREFIX = re.compile(r"gsk_|\bBearer\s|\bsk-|\bghp_|github_pat_|\bhf_|\beyJ[\w-]{10,}")
# API keys are long unbroken runs of letters and digits; names in these tables are not.
LONG_TOKEN = re.compile(r"(?=[A-Za-z]*\d)(?=\d*[A-Za-z])[A-Za-z0-9]{24,}")


class ExportRefused(Exception):
    pass


def recent(frame: pd.DataFrame, days: int, keep: pd.Series | None = None) -> pd.DataFrame:
    """Rows within ``days`` of the newest one, plus the rows marked in ``keep``."""
    if frame.empty:
        return frame
    wanted = frame["created_at"] > frame["created_at"].max() - pd.Timedelta(days=days)
    if keep is not None:
        wanted |= keep
    return frame.loc[wanted]


def newest_rows(frame: pd.DataFrame, count: int = SHOWN_ROWS) -> pd.Series:
    """Marks the first ``count`` rows of a frame that is ordered newest first."""
    return pd.Series(range(len(frame)), index=frame.index) < count


def registry_table() -> pd.DataFrame:
    """The champions with their stored metrics and the time each was registered."""
    for attempt in range(data.READ_ATTEMPTS):
        try:
            table = data._registry_rows()
            # The registry gives epoch milliseconds.
            return table.assign(created=pd.to_datetime(table["created"], unit="ms", utc=True))
        except Exception:
            if attempt == data.READ_ATTEMPTS - 1:
                raise


LOADERS = {
    "observations": lambda: data.load_recent_observations(OBSERVATION_HOURS, data.FEATURE_STORE),
    "forecast": lambda: data.load_forecast(data.FEATURE_STORE),
    "forecast_history": lambda: data.load_forecast_history(data.FEATURE_STORE),
    "alerts": lambda: data.load_alerts(data.FEATURE_STORE),
    "weather_report": lambda: data.load_weather_report(data.FEATURE_STORE),
    "agent_calls": lambda: data.load_agent_calls(data.FEATURE_STORE),
    "failed_calls": lambda: data.load_failed_calls(data.FEATURE_STORE),
    "drift_events": lambda: data.load_drift_events(data.FEATURE_STORE),
    "explanations": lambda: data.load_explanations(data.FEATURE_STORE),
    "model_table": registry_table,
}


def trim(name: str, frame: pd.DataFrame) -> pd.DataFrame:
    """Only the rows a page can show."""
    if name == "forecast_history":
        return data.compared_with_actuals(frame)[data.COLUMNS[name]]
    if name == "alerts":
        return recent(frame, ALERT_DAYS)
    if name == "agent_calls":
        fallbacks = data.delivered_answers(frame)
        fallbacks = fallbacks.loc[fallbacks["fallback_level"] > 0].head(SHOWN_ROWS)
        keep = newest_rows(frame) | frame.index.isin(fallbacks.index)
        return recent(frame, CALL_DAYS, keep)
    if name == "failed_calls":
        return recent(frame, CALL_DAYS, newest_rows(frame))
    if name == "drift_events":
        return recent(frame, DRIFT_DAYS, frame["triggered"].fillna(False).astype(bool))
    return frame


def read_tables(loaders: dict) -> dict[str, pd.DataFrame]:
    """Every table, trimmed. Any failed read stops the export."""
    tables = {}
    for name, load in loaders.items():
        frame = load()
        # A partial snapshot would replace a good one, so refuse instead.
        for key in ("problem", "missing"):
            if key in frame.attrs:
                raise ExportRefused(f"{name}: {key} {frame.attrs[key]}")
        tables[name] = trim(name, frame)
    for name in ("observations", "model_table"):
        if tables[name].empty:
            raise ExportRefused(f"{name} is empty, which should not happen.")
    return tables


# Tables a degraded run produces, with the columns that identify one row.
MERGE_KEYS = {
    "observations": ["timestamp_utc"],
    "forecast": ["metric", "target_time_utc", "origin_time_utc"],
    "forecast_history": ["metric", "target_time_utc", "origin_time_utc"],
    "alerts": ["created_at", "metric", "level"],
    "weather_report": ["created_at"],
    "agent_calls": ["created_at", "agent", "model", "status", "latency_ms"],
    "failed_calls": ["created_at", "agent", "model", "error"],
    "drift_events": ["created_at", "kind", "metric"],
}
# Every agents run writes at least one of these, so they date the Feature Store.
RUN_TABLES = ("weather_report", "drift_events", "alerts", "agent_calls")


def read_folder(folder: Path | None) -> dict[str, pd.DataFrame]:
    """The mergeable tables found in a snapshot folder; none when there is no folder."""
    found = {}
    for name in MERGE_KEYS:
        path = folder / f"{name}.csv" if folder else None
        if path and path.exists():
            found[name] = data.parse_csv(path.read_text(encoding="utf-8"), name)
    return found


def read_info(folder: Path | None, filename: str) -> dict:
    path = folder / filename if folder else None
    return json.loads(path.read_text(encoding="utf-8")) if path and path.exists() else {}


def newest_degraded(previous: Path | None, overlay: Path | None) -> dict | None:
    """generated_at and reasons of the newest degraded run known, if any."""
    found = [read_info(previous, data.MANIFEST).get("degraded"), read_info(overlay, DEGRADED_FILE)]
    found = [info for info in found if info]
    return max(found, key=lambda info: pd.Timestamp(info["generated_at"]), default=None)


def still_degraded(tables: dict, degraded: dict | None) -> bool:
    """True until the Feature Store holds an agents run newer than the degraded one."""
    if degraded is None:
        return False
    stored = [tables[name]["created_at"].max() for name in RUN_TABLES
              if name in tables and not tables[name].empty]
    return not stored or pd.Timestamp(degraded["generated_at"]) > max(stored)


def merge(name: str, frames: list[pd.DataFrame]) -> pd.DataFrame:
    """The rows of every frame; for the same row the later frame wins."""
    filled = [frame for frame in frames if not frame.empty]
    if not filled:
        return frames[0]
    rows = pd.concat(filled, ignore_index=True)
    rows = rows.drop_duplicates(MERGE_KEYS[name], keep="last").reset_index(drop=True)
    if name == "observations":
        rows = rows.sort_values("timestamp_utc")
        cutoff = rows["timestamp_utc"].max() - pd.Timedelta(hours=OBSERVATION_HOURS)
        return rows.loc[rows["timestamp_utc"] > cutoff].reset_index(drop=True)
    if name == "forecast":
        return data.latest_forecast(rows)
    if name == "forecast_history":
        return trim(name, rows)
    rows = rows.sort_values("created_at", ascending=False, kind="stable").reset_index(drop=True)
    return rows.head(1) if name == "weather_report" else trim(name, rows)


def lay_over(tables: dict, previous: Path | None, overlay: Path | None) -> dict | None:
    """Merge the published and degraded rows into ``tables``. Returns the degraded info."""
    degraded = newest_degraded(previous, overlay)
    active = still_degraded(tables, degraded)
    published, run = read_folder(previous), read_folder(overlay)
    for name in MERGE_KEYS:
        if name not in tables:
            continue
        older = [published.get(name), run.get(name)]
        older = [frame for frame in older if frame is not None]
        if not older:
            continue
        # While degraded the Feature Store is the oldest source, afterwards the newest.
        ordered = [tables[name], *older] if active else [*older, tables[name]]
        tables[name] = merge(name, ordered)
    return degraded if active else None


def find_secrets(tables: dict[str, pd.DataFrame]) -> list[str]:
    """The "file.column" of every text column holding something like a secret."""
    found = []
    for name, frame in tables.items():
        for column in frame.columns:
            values = frame[column]
            if pd.api.types.is_numeric_dtype(values) or pd.api.types.is_datetime64_any_dtype(values):
                continue
            if any(
                SECRET_PREFIX.search(text) or LONG_TOKEN.search(text)
                for text in values.dropna().astype(str)
            ):
                found.append(f"{name}.{column}")
    return found


def source_commit() -> str | None:
    if os.environ.get("GITHUB_SHA"):
        return os.environ["GITHUB_SHA"]
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True,
            cwd=Path(__file__).parent,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def export(target: Path, loaders: dict = LOADERS, now: pd.Timestamp | None = None,
           previous: Path | None = None, overlay: Path | None = None) -> dict:
    """Read, check, then write. Nothing is written when a check fails."""
    tables = read_tables(loaders)
    degraded = lay_over(tables, previous, overlay)
    secrets = find_secrets(tables)
    if secrets:
        # The column only: printing the value would leak it into the log.
        raise ExportRefused(f"Something like a secret is in: {', '.join(secrets)}")
    files = {
        f"{name}.csv": frame.to_csv(index=False, lineterminator="\n").encode("utf-8")
        for name, frame in tables.items()
    }
    total = sum(len(content) for content in files.values())
    if total > MAX_TOTAL_BYTES:
        raise ExportRefused(f"{total} bytes is over the limit of {MAX_TOTAL_BYTES}.")
    now = pd.Timestamp.now(tz="UTC") if now is None else now
    manifest = {
        "exported_at": now.isoformat(timespec="seconds"),
        "source_commit": source_commit(),
        "mode": "degraded" if degraded else "normal",
        **({"degraded": degraded} if degraded else {}),
        "rows": {name: len(frame) for name, frame in tables.items()},
        "bytes": {name: len(content) for name, content in files.items()},
    }
    target.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        (target / name).write_bytes(content)
    (target / data.MANIFEST).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True, help="folder to write into")
    parser.add_argument("--previous", type=Path, help="the snapshot published now")
    parser.add_argument("--overlay", type=Path, help="results of a degraded agents run")
    arguments = parser.parse_args()
    try:
        manifest = export(arguments.out, previous=arguments.previous, overlay=arguments.overlay)
    except ExportRefused as error:
        print(f"Export refused: {error}")
        return 1
    for name, size in manifest["bytes"].items():
        print(f"{name:24} {manifest['rows'][name.removesuffix('.csv')]:>6} rows {size:>8} bytes")
    print(f"mode {manifest['mode']}")
    print(f"total {sum(manifest['bytes'].values())} bytes (limit {MAX_TOTAL_BYTES})")
    return 0


if __name__ == "__main__":
    sys.exit(main())

import calendar
import logging
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import requests

from agentweather.config import LATITUDE, LONGITUDE
from agentweather.sources import open_meteo
from agentweather.sources._common import FRAME_COLUMNS, TIME_COLUMN, empty_frame


ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
REPORT_PATH = ROOT / "docs" / "backfill_report.md"
POLITE_DELAY_SECONDS = 1.0
RANGES = ((6, "6 months"), (12, "1 year"), (24, "2 years"))
UPGRADE_TERMS = ("upgrade", "professional plan", "plan required", "subscription")
WEATHER_COLUMNS = tuple(open_meteo.WEATHER_FIELDS.values())
AIR_QUALITY_COLUMNS = tuple(open_meteo.AIR_QUALITY_FIELDS.values())

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)


@dataclass
class FetchResult:
    frame: pd.DataFrame
    error: str | None = None
    upgrade_needed: bool = False


def date_chunks(start: date, end: date) -> Iterable[tuple[date, date]]:
    if start > end:
        raise ValueError("start must be on or before end.")
    chunk_start = start
    while chunk_start <= end:
        chunk_end = min(chunk_start + timedelta(days=13), end)
        yield chunk_start, chunk_end
        chunk_start = chunk_end + timedelta(days=1)


def subtract_months(value: date, months: int) -> date:
    month_index = value.year * 12 + value.month - 1 - months
    year, month = divmod(month_index, 12)
    day = min(value.day, calendar.monthrange(year, month + 1)[1])
    return date(year, month + 1, day)


def _request_data(
    url: str,
    params: Mapping[str, Any],
    getter: Callable[..., Any],
) -> tuple[dict[str, Any] | None, str | None, bool]:
    try:
        response = getter(url, params=params, timeout=(3, 20))
    except requests.RequestException as error:
        return None, f"request blocked by {type(error).__name__}", False

    if response.status_code == 429:
        return None, "HTTP 429 rate limit", False
    if not response.ok:
        try:
            payload = response.json()
        except ValueError:
            payload = {}
        reason = str(payload.get("reason", "")) if isinstance(payload, dict) else ""
        upgrade_needed = any(term in reason.lower() for term in UPGRADE_TERMS)
        detail = f": {reason}" if reason else ""
        return None, f"HTTP {response.status_code}{detail}", upgrade_needed

    try:
        payload = response.json()
    except ValueError:
        return None, "invalid JSON response", False
    if not isinstance(payload, dict):
        return None, "unexpected JSON response", False

    reason = str(payload.get("reason", ""))
    if payload.get("error") is True or "hourly" not in payload:
        upgrade_needed = any(
            term in reason.lower() for term in UPGRADE_TERMS
        )
        return None, reason or "API response did not contain hourly data", upgrade_needed
    return payload, None, False


def _hourly_frame(payload: Mapping[str, Any], weather: bool) -> pd.DataFrame:
    if weather:
        return open_meteo._hourly_frame(
            payload, open_meteo.WEATHER_FIELDS, "Open-Meteo historical weather"
        )
    return open_meteo._hourly_frame(
        payload, open_meteo.AIR_QUALITY_FIELDS, "Open-Meteo historical air quality"
    )


def _fetch_range(
    start: date,
    end: date,
    getter: Callable[..., Any],
    sleep: Callable[[float], None],
) -> tuple[pd.DataFrame, pd.DataFrame, str | None, bool]:
    frames: dict[str, list[pd.DataFrame]] = {"weather": [], "air_quality": []}
    sources = (
        (
            "weather",
            open_meteo.HISTORICAL_WEATHER_URL,
            {
                "hourly": ",".join(open_meteo.WEATHER_FIELDS),
                "temperature_unit": "celsius",
                "precipitation_unit": "mm",
                "wind_speed_unit": "ms",
            },
            True,
        ),
        (
            "air_quality",
            open_meteo.AIR_QUALITY_URL,
            {"hourly": ",".join(open_meteo.AIR_QUALITY_FIELDS)},
            False,
        ),
    )
    previous_request = False
    for chunk_start, chunk_end in date_chunks(start, end):
        for name, url, fields, is_weather in sources:
            if previous_request:
                sleep(POLITE_DELAY_SECONDS)
            params = {
                **fields,
                "latitude": LATITUDE,
                "longitude": LONGITUDE,
                "start_date": chunk_start.isoformat(),
                "end_date": chunk_end.isoformat(),
                "timezone": "UTC",
                "timeformat": "iso8601",
            }
            payload, error, upgrade_needed = _request_data(url, params, getter)
            previous_request = True
            if error:
                return (
                    _combine(frames["weather"]),
                    _combine(frames["air_quality"]),
                    f"{name} {chunk_start} to {chunk_end}: {error}",
                    upgrade_needed,
                )
            frame = _hourly_frame(payload, is_weather)
            if frame.empty:
                return (
                    _combine(frames["weather"]),
                    _combine(frames["air_quality"]),
                    f"{name} {chunk_start} to {chunk_end}: no hourly rows",
                    False,
                )
            frames[name].append(frame)
    return _combine(frames["weather"]), _combine(frames["air_quality"]), None, False


def _combine(frames: list[pd.DataFrame]) -> pd.DataFrame:
    if not frames:
        return empty_frame()
    return (
        pd.concat(frames, ignore_index=True)
        .drop_duplicates(subset=[TIME_COLUMN], keep="last")
        .sort_values(TIME_COLUMN)
        .reset_index(drop=True)
    )


def _longest_missing_hours(values: pd.Series) -> int:
    if values.empty:
        return 0
    missing = values.isna().to_numpy()
    longest = current = 0
    for is_missing in missing:
        current = current + 1 if is_missing else 0
        longest = max(longest, current)
    return longest


def _complete_frame(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty:
        return frame
    frame = frame.set_index(TIME_COLUMN).sort_index()
    hours = pd.date_range(frame.index.min(), frame.index.max(), freq="h", tz="UTC")
    return frame.reindex(hours).rename_axis(TIME_COLUMN).reset_index()


def _source_metrics(frame: pd.DataFrame, columns: tuple[str, ...]) -> list[str]:
    frame = _complete_frame(frame)
    if frame.empty:
        return ["- No hourly data returned."]
    non_null = frame.loc[:, columns].notna()
    first_valid = {}
    for column in non_null.columns:
        timestamps = frame.loc[non_null[column], TIME_COLUMN]
        first_valid[column] = timestamps.min() if not timestamps.empty else None
    earliest = [value for value in first_valid.values() if value is not None]
    lines = [
        f"- Earliest non-missing value: "
        f"{min(earliest).isoformat() if earliest else 'none'}.",
        f"- Hourly rows (including missing hours between returned timestamps): {len(frame)}.",
        "",
        "| Column | Missing share | Longest consecutive missing gap (hours) | Earliest non-missing |",
        "|---|---:|---:|---|",
    ]
    for column in non_null.columns:
        earliest_value = first_valid[column]
        earliest_text = earliest_value.isoformat() if earliest_value is not None else "none"
        share = 1 - non_null[column].mean()
        gap = _longest_missing_hours(frame[column])
        lines.append(f"| `{column}` | {share:.2%} | {gap} | {earliest_text} |")
    return lines


def _write_range_data(
    range_name: str,
    weather: pd.DataFrame,
    air_quality: pd.DataFrame,
    output_dir: Path,
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    weather.to_csv(output_dir / f"karachi_weather_{range_name}.csv", index=False)
    air_quality.to_csv(output_dir / f"karachi_air_quality_{range_name}.csv", index=False)


def _report(
    today: date,
    attempts: list[dict[str, Any]],
    stopped_reason: str | None,
    upgrade_needed: bool,
) -> str:
    lines = [
        "# Backfill feasibility report",
        "",
        f"Checked on {today.isoformat()} for Karachi (24.8607, 67.0011).",
        "",
        "## Request limits and method",
        "",
        "**Verified from the Open-Meteo pricing documentation:** the free public API "
        "limits are 600 calls/minute, 5,000/hour, 10,000/day, and 300,000/month. "
        "Requests spanning more than two weeks may count as multiple calls. "
        "This check requests at most 14 days per call, one weather and one air-quality "
        "request per chunk, with a one-second delay between requests. Even the "
        "two-year attempt is far below the published limits.",
        "",
        "The weather history endpoint is the Historical Forecast API; AQI, UV, and "
        "particulate data use the same Open-Meteo Air Quality API as the live fetcher. "
        "Raw API-derived hourly CSVs are stored under `data/raw/` and are not for commit.",
        "",
        "## Results by attempted range",
    ]
    for attempt in attempts:
        lines.extend(
            [
                "",
                f"### {attempt['label']} ({attempt['start']} to {attempt['end']})",
                "",
                f"Result: **{'blocked' if attempt['error'] else 'completed'}**.",
                f"Plan upgrade needed in an API response: "
                f"**{'yes' if attempt['upgrade_needed'] else 'no'}**.",
                "",
                "#### Weather",
                "",
                *_source_metrics(attempt["weather"], WEATHER_COLUMNS),
                "",
                "#### Air quality (AQI, UV, PM2.5, PM10)",
                "",
                *_source_metrics(attempt["air_quality"], AIR_QUALITY_COLUMNS),
            ]
        )
        if attempt["error"]:
            lines.extend(["", f"Stopped at: `{attempt['error']}`."])
    if stopped_reason:
        lines.extend(["", f"Overall stopping reason: `{stopped_reason}`."])
    lines.extend(
        [
            "",
            "## Comparability and preferred history",
            "",
            "**Verified from the API documentation and project request mappings:** "
            "the weather fields use the same variable identifiers and units for live "
            "and historical-forecast requests (Celsius, mm, m/s, percent, degrees); "
            "both are requested as hourly UTC timestamps. The Historical Forecast "
            "API documentation says its data uses the same models, parameters, and "
            "response format as the live Forecast API. AQI, UV, PM2.5, and PM10 use "
            "the same variable identifiers and Air Quality API endpoint for live "
            "and history.",
            "",
            "**Verified recommendation:** historical-forecast/archive data is the "
            "better match for the live weather job because it replays forecast-model "
            "history using the live API's model conventions and format. The separate "
            "Historical Weather API reanalysis is intended for consistent long-term "
            "climate analysis, not a reconstruction of forecasts as issued.",
            "",
            "**Not verified:** this report does not prove that historical values "
            "numerically equal forecasts from the time they were issued, nor does "
            "it compare every live and historical row value-by-value.",
            "",
            "## Verification status",
            "",
            "- **Verified from docs:** free-tier request limits and two-week "
            "multi-call billing threshold (Open-Meteo pricing page).",
            "- **Verified by this run:** actual requested date ranges, returned rows, "
            "missingness, longest gaps, and whether API responses required a plan "
            "upgrade.",
            f"- Plan upgrade indication observed: **{'yes' if upgrade_needed else 'no'}**.",
        ]
    )
    return "\n".join(lines) + "\n"


def run_backfill_check(
    today: date | None = None,
    output_dir: Path = RAW_DIR,
    report_path: Path = REPORT_PATH,
    getter: Callable[..., Any] = requests.get,
    sleep: Callable[[float], None] = time.sleep,
) -> str:
    today = today or datetime.now(timezone.utc).date()
    attempts: list[dict[str, Any]] = []
    stopped_reason = None
    upgrade_needed = False
    for months, label in RANGES:
        start = subtract_months(today, months)
        weather, air_quality, error, upgrade = _fetch_range(start, today, getter, sleep)
        range_name = label.replace(" ", "_")
        _write_range_data(range_name, weather, air_quality, output_dir)
        attempts.append(
            {
                "label": label,
                "start": start,
                "end": today,
                "weather": weather,
                "air_quality": air_quality,
                "error": error,
                "upgrade_needed": upgrade,
            }
        )
        upgrade_needed = upgrade_needed or upgrade
        if error:
            stopped_reason = error
            break
    report = _report(today, attempts, stopped_reason, upgrade_needed)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(report, encoding="utf-8")
    print(report)
    return report


if __name__ == "__main__":
    run_backfill_check()

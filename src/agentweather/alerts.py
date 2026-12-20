"""Alert rules over a 24 hour forecast. Pure functions, no LLM.

Every threshold is proposed, to be confirmed by Humna. docs/alert_rules.md says
where each number comes from.
"""

import math
import time
from dataclasses import dataclass

import pandas as pd

from agentweather.config import TIMEZONE
from agentweather.eda import AQI_CATEGORIES, UV_CATEGORIES
from agentweather.llm.records import new_event_id


LEVELS = ("info", "warning", "severe")

# Lowest value of each level. AQI and UV are category starts, compared after
# rounding to a whole number as the categories are.
AQI_LIMITS = (101, 151, 201)
UV_LIMITS = (6, 8, 11)
# Percentiles from scripts/alert_thresholds.py.
HEAT_LIMITS_C = (34.6, 35.7, 37.3)
COLD_LIMITS_C = (15.2, 14.5, 12.6)
WIND_LIMITS_MS = (5.5, 5.9, 6.5)
RAIN_LIMITS_MM = (1.0, 7.0, 15.0)
RAIN_MIN_PROBABILITY = 64.0


@dataclass(frozen=True)
class Rule:
    metric: str
    what: str
    unit: str
    limits: tuple[float, float, float]
    below: bool = False
    whole: bool = False
    categories: tuple = ()


RULES = (
    Rule("aqi", "US AQI", "", AQI_LIMITS, whole=True, categories=AQI_CATEGORIES),
    Rule("uv_index", "UV index", "", UV_LIMITS, whole=True, categories=UV_CATEGORIES),
    Rule("temperature_c", "Heat: temperature", " C", HEAT_LIMITS_C),
    Rule("temperature_c", "Cold: temperature", " C", COLD_LIMITS_C, below=True),
    Rule("precip_mm", "Heavy rain: hourly rain", " mm", RAIN_LIMITS_MM),
    Rule("wind_speed", "Strong wind: wind speed", " m/s", WIND_LIMITS_MS),
)


def _hours_text(first: pd.Timestamp, last: pd.Timestamp) -> str:
    first, last = first.tz_convert(TIMEZONE), last.tz_convert(TIMEZONE)
    if first == last:
        return f"{first:%a %H:%M}"
    return f"{first:%a %H:%M} to {last:%a %H:%M}"


def _record(rule: Rule, values: pd.Series, created_at: int) -> dict | None:
    """One alert at the highest level reached, over the hours at that level."""
    if rule.whole:
        values = (values + 0.5).map(math.floor)
    peak = values.min() if rule.below else values.max()
    reached = [
        level for level, limit in enumerate(rule.limits)
        if (peak <= limit if rule.below else peak >= limit)
    ]
    if not reached:
        return None
    level = max(reached)
    limit = rule.limits[level]
    hours = values.index[values <= limit if rule.below else values >= limit]
    first, last = hours.min(), hours.max()

    side = "or lower" if rule.below else "or higher"
    reason = f"{rule.what} reaches {peak:g}{rule.unit}; the {LEVELS[level]} limit is " \
             f"{limit:g}{rule.unit} {side}"
    if rule.categories:
        name = next(label for upper, label in rule.categories if peak <= upper)
        reason += f" ({name})"
    if rule.metric == "precip_mm":
        reason += f", with a rain probability of {RAIN_MIN_PROBABILITY:g}% or more"
    reason += "."
    text = _hours_text(first, last)
    return {
        "event_id": new_event_id(),
        "created_at": created_at,
        "metric": rule.metric,
        "level": LEVELS[level],
        "hours": text,
        "first_hour": int(first.timestamp()),
        "last_hour": int(last.timestamp()),
        "peak_value": float(peak),
        "threshold": float(limit),
        "reason": reason,
        "message_text": f"{LEVELS[level].capitalize()}: {reason} Hours (Karachi time): {text}.",
    }


def evaluate(forecast: pd.DataFrame, created_at: int | None = None) -> list[dict]:
    """Rows for alert_log from columns target_time_utc, metric and value.

    Metrics that are not in the forecast, and missing values, raise no alert.
    """
    created_at = int(time.time()) if created_at is None else created_at
    frame = forecast.assign(
        target_time_utc=pd.to_datetime(forecast["target_time_utc"], utc=True)
    )
    table = frame.pivot_table(
        index="target_time_utc", columns="metric", values="value", aggfunc="last"
    )
    alerts = []
    for rule in RULES:
        if rule.metric not in table:
            continue
        values = table[rule.metric].dropna()
        if rule.metric == "precip_mm":
            # Amount and probability must both be high in the same hour.
            if "precip_prob" not in table:
                continue
            likely = table["precip_prob"] >= RAIN_MIN_PROBABILITY
            values = values.loc[likely.reindex(values.index, fill_value=False)]
        if values.empty:
            continue
        found = _record(rule, values.astype(float), created_at)
        if found:
            alerts.append(found)
    return alerts

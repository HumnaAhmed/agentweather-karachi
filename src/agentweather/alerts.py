"""Alert rules over a 24 hour forecast. Pure functions, no LLM.

Every threshold is confirmed by Humna on 27 December 2026. docs/alert_rules.md says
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
    # Decimals shown for the peak in the text; the comparison uses the exact value.
    decimals: int = 1
    categories: tuple = ()


RULES = (
    Rule("aqi", "US AQI", "", AQI_LIMITS, whole=True, decimals=0, categories=AQI_CATEGORIES),
    Rule("uv_index", "UV index", "", UV_LIMITS, whole=True, decimals=0, categories=UV_CATEGORIES),
    Rule("temperature_c", "Heat: temperature", " C", HEAT_LIMITS_C),
    Rule("temperature_c", "Cold: temperature", " C", COLD_LIMITS_C, below=True),
    Rule("precip_mm", "Heavy rain: hourly rain", " mm", RAIN_LIMITS_MM),
    Rule("wind_speed", "Strong wind: wind speed", " m/s", WIND_LIMITS_MS),
)


# The labels of the three lines in message_text, in this order.
AUDIENCES = ("Public", "Sensitive groups", "Outdoor workers")

# Advice used when no model words the alert: one sentence per audience, in the
# order above. General care only, not medical advice. Cold has its own key
# because it shares the temperature metric with heat.
ADVICE = {
    "aqi": {
        "info": (
            "Most people can carry on as usual.",
            "Consider reducing long or hard exertion outdoors.",
            "Take breaks away from traffic and dust when you can.",
        ),
        "warning": (
            "Limit long or hard exertion outdoors.",
            "Reduce time and exertion outdoors.",
            "Take more breaks and do the heaviest work when the air is better.",
        ),
        "severe": (
            "Avoid hard exertion outdoors.",
            "Stay indoors if you can.",
            "Cut heavy work to the minimum and take frequent breaks indoors.",
        ),
    },
    "uv_index": {
        "info": (
            "Use shade, cover up and use sunscreen around midday.",
            "Take extra care to stay out of the midday sun.",
            "Cover your head, arms and neck, and rest in the shade.",
        ),
        "warning": (
            "Limit time in direct sun around midday.",
            "Avoid direct sun around midday.",
            "Work in the shade around midday where possible and keep covered.",
        ),
        "severe": (
            "Avoid direct sun around midday.",
            "Stay out of direct sun.",
            "Move work out of direct sun around midday.",
        ),
    },
    "temperature_c": {
        "info": (
            "Drink water often and use shade.",
            "Stay in cool places and drink water often.",
            "Drink water often and take breaks in the shade.",
        ),
        "warning": (
            "Limit activity in the hottest hours and drink water often.",
            "Stay indoors in a cool place during the hottest hours.",
            "Take frequent shade breaks and drink water before you feel thirsty.",
        ),
        "severe": (
            "Avoid activity outdoors in the hottest hours.",
            "Stay in a cool place and have someone check on you.",
            "Stop heavy work in the hottest hours and watch each other for heat stress.",
        ),
    },
    "temperature_c_cold": {
        "info": (
            "Wear an extra layer.",
            "Keep warm and add layers.",
            "Wear layers, especially early in the morning and at night.",
        ),
        "warning": (
            "Dress warmly.",
            "Stay warm indoors when you can.",
            "Wear warm layers and take warm breaks.",
        ),
        "severe": (
            "Dress warmly and limit time in the cold.",
            "Stay indoors and keep warm.",
            "Limit time in the cold and take frequent warm breaks.",
        ),
    },
    "precip_mm": {
        "info": (
            "Carry rain cover and take care on wet roads.",
            "Plan trips so you can avoid getting soaked.",
            "Take care on wet and slippery surfaces.",
        ),
        "warning": (
            "Avoid flooded streets and delay trips if you can.",
            "Stay indoors if you can.",
            "Pause work in flooded places and keep away from electrical equipment.",
        ),
        "severe": (
            "Stay indoors and keep out of flood water.",
            "Stay indoors and arrange help early if you may need it.",
            "Stop outdoor work and move to a safe, dry place.",
        ),
    },
    "wind_speed": {
        "info": (
            "Secure loose items.",
            "Take care outdoors where dust or loose items may blow.",
            "Secure tools and materials.",
        ),
        "warning": (
            "Secure loose items and keep clear of weak structures.",
            "Limit time outdoors.",
            "Take care at height and secure equipment.",
        ),
        "severe": (
            "Stay indoors and away from trees and signboards.",
            "Stay indoors.",
            "Stop work at height and stay clear of loose structures.",
        ),
    },
}


def audience_text(lines) -> str:
    return "\n".join(f"{label}: {line}" for label, line in zip(AUDIENCES, lines))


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
    reason = f"{rule.what} reaches {peak:.{rule.decimals}f}{rule.unit}; the {LEVELS[level]} limit is " \
             f"{limit:g}{rule.unit} {side}"
    if rule.categories:
        name = next(label for upper, label in rule.categories if peak <= upper)
        reason += f" ({name})"
    if rule.metric == "precip_mm":
        reason += f", with a rain probability of {RAIN_MIN_PROBABILITY:g}% or more"
    reason += "."
    text = _hours_text(first, last)
    key = f"{rule.metric}_cold" if rule.below else rule.metric
    public, sensitive, workers = ADVICE[key][LEVELS[level]]
    summary = f"{LEVELS[level].capitalize()}: {reason} Hours (Karachi time): {text}."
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
        "message_text": audience_text((f"{summary} {public}", sensitive, workers)),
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

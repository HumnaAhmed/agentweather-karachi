"""The weather report agent: one short report on the next 24 hours."""

import re

import pandas as pd

from agentweather import dashboard_data as view
from agentweather.agents.state import Deps, RunState
from agentweather.llm.client import TEMPLATE, TEMPLATE_LEVEL
from agentweather.llm.records import new_event_id


AGENT = "report_agent"
MIN_CHARS, MAX_CHARS = 200, 1500
_LEFTOVER = re.compile(r"[{}<>]|\[[^\]]*\]|\bTODO\b|\bXX+\b|\bN/A\b|\b[Nn]a[Nn]\b|\bNone\b")


_NUMBER = re.compile(r"[0-9]+(?:\.[0-9]+)?")
# "next 24 hours" is in the template and the prompt, not in the facts.
_ALWAYS_ALLOWED = ("24",)


def unsupported_number(text: str, facts_text: str) -> str | None:
    """A number in the text that is not in the facts, allowing for rounding, or None."""
    given = [float(n) for n in _NUMBER.findall(facts_text + " " + " ".join(_ALWAYS_ALLOWED))]
    for found in _NUMBER.findall(text):
        digits = len(found.partition(".")[2])
        if not any(round(value, digits) == float(found) for value in given):
            return found
    return None


def sanity_problem(text: str, facts_text: str | None = None) -> str | None:
    """Why a model answer is unusable, or None.

    With facts_text, every number in the text must also be in the facts. This
    catches invented numbers, not a real number used for the wrong thing.
    """
    if not text or not text.strip():
        return "empty"
    if not MIN_CHARS <= len(text.strip()) <= MAX_CHARS:
        return f"length {len(text.strip())} outside {MIN_CHARS}-{MAX_CHARS}"
    if _LEFTOVER.search(text):
        return "unfilled placeholder"
    if not re.search(r"\d", text):
        return "no numbers"
    if facts_text is not None and (invented := unsupported_number(text, facts_text)):
        return f"number {invented} is not in the given facts"
    return None


def _clock(stamp: pd.Timestamp) -> str:
    return view.to_local(stamp).strftime("%a %H:%M")


def facts(forecast: pd.DataFrame, alerts: list[dict]) -> list[str]:
    """Numeric lines about the 24 hours. They are the template and the model's input."""
    table = forecast.pivot_table(index="target_time_utc", columns="metric", values="value",
                                 aggfunc="last").sort_index()
    first, last = table.index[0], table.index[-1]
    lines = [f"Hours covered (Karachi time): {_clock(first)} to {_clock(last)}."]

    def span(metric, unit, digits=1):
        series = table[metric]
        return (f"{series.min():.{digits}f} to {series.max():.{digits}f}{unit}, "
                f"highest at {_clock(series.idxmax())}")

    lines.append(f"Temperature: {span('temperature_c', ' C')}.")
    aqi = table["aqi"]
    peak = view.aqi_category(aqi.max())
    lines.append(f"US AQI: {aqi.min():.0f} to {aqi.max():.0f}, highest at {_clock(aqi.idxmax())} ({peak}).")
    rain = table["precip_mm"].sum()
    lines.append(f"Rain: {rain:.1f} mm in total, highest chance {table['precip_prob'].max():.0f}% "
                 f"at {_clock(table['precip_prob'].idxmax())}.")
    lines.append(f"Humidity: {span('humidity_pct', ' %', 0)}.")
    uv = table["uv_index"]
    lines.append(f"UV index: up to {uv.max():.1f} at {_clock(uv.idxmax())} "
                 f"({view.uv_category(uv.max())}).")
    direction = view.circular_mean(table["wind_dir"])
    lines.append(f"Wind: {table['wind_speed'].min():.1f} to {table['wind_speed'].max():.1f} m/s, "
                 f"mostly from the {view.compass_name(direction)} ({direction:.0f} degrees)."
                 if direction is not None else
                 f"Wind: {table['wind_speed'].min():.1f} to {table['wind_speed'].max():.1f} m/s.")
    if alerts:
        lines.append("Alerts: " + " ".join(a["reason"] for a in alerts))
    else:
        lines.append("Alerts: none.")
    return lines


def template_text(forecast: pd.DataFrame, alerts: list[dict]) -> str:
    return "Karachi, next 24 hours. " + " ".join(facts(forecast, alerts))


def prompt_text(forecast: pd.DataFrame, alerts: list[dict]) -> str:
    return (
        "You write a short weather report for Karachi, in the style of a news bulletin. "
        "Rules: Do not greet anyone. Do not say the time of day (no morning, afternoon, "
        "evening, tonight, today, later, soon). State only the facts and ranges below, with "
        "their numbers and the clock times given. Do not describe trends, rises, falls or "
        "timing that is not in the numbers, and do not add any number. Every value below is "
        "a forecast: call it forecast or expected, never recorded, observed or measured. "
        "Only a value that is named as the latest observation may be called observed. "
        "Plain text, one paragraph of 80 to 140 words, no headings, no lists, no placeholders.\n\n"
        + "\n".join(f"- {line}" for line in facts(forecast, alerts))
    )


def run(state: RunState, deps: Deps) -> dict:
    forecast = state.get("forecast")
    if forecast is None:
        return {"problems": ["report: skipped, there is no forecast"]}
    alerts = state.get("alerts") or []
    fallback = template_text(forecast, alerts)
    given = "\n".join(facts(forecast, alerts))
    generation = deps.generate(prompt_text(forecast, alerts), AGENT, "weather_report", fallback)
    text, provider, model, level = (generation.text, generation.provider, generation.model,
                                    generation.fallback_level)
    if level < TEMPLATE_LEVEL:
        problem = sanity_problem(text, given)
        if problem:
            deps.log.add_failure(AGENT, "report_sanity", f"SanityCheckFailed: {problem}",
                                 level, provider, model, text[:500])
            text, provider, model, level = fallback, TEMPLATE, TEMPLATE, TEMPLATE_LEVEL
    origin = int(pd.Timestamp(forecast["origin_time_utc"].max()).timestamp())
    row = {
        "event_id": new_event_id(), "created_at": int(deps.now().timestamp()), "text": text,
        "provider": provider, "model": model, "fallback_level": level,
        "forecast_origin_time": origin,
    }
    deps.log.add("weather_report_log", [row])
    return {"report": row}

"""Measure how the agents have performed, from the public dashboard snapshot only.

It reads the CSV files of the git branch dashboard-data with "git show", so it
needs no Hopsworks key and spends none of its budget. The branch is never checked
out. The result is printed and written to docs/agent_performance.md.

    python scripts/agent_performance.py            # fetches the branch first
    python scripts/agent_performance.py --no-fetch # uses the last fetch

The snapshot keeps only recent rows (see scripts/export_dashboard_data.py), so every
number here describes that window, not the whole life of the agents.
"""

import argparse
import io
import json
import math
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from agentweather.config import TIMEZONE


BRANCH = "origin/dashboard-data"
FILES = ("agent_calls", "failed_calls", "alerts", "weather_report", "drift_events", "forecast_history")
DOC = Path(__file__).resolve().parents[1] / "docs" / "agent_performance.md"
TEST_ROW = pd.Timestamp("2000-01-01", tz="UTC")   # created_at 946684800
DELIVERED = ("success", "fallback_template")
MATCH_SECONDS = 120        # an alert and the call that worded it are logged together
MIN_ALERTS = 10            # fewer checked alerts than this: no conclusions
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


# ---------- reading the snapshot

def git(*arguments: str) -> str:
    done = subprocess.run(["git", *arguments], capture_output=True, text=True,
                          encoding="utf-8", check=True)
    return done.stdout


def read_csv(name: str) -> pd.DataFrame:
    """One snapshot file as a frame; only an empty field is missing."""
    text = git("show", f"{BRANCH}:{name}.csv")
    frame = pd.read_csv(io.StringIO(text), keep_default_na=False, na_values=[""])
    for column in ("created_at", "target_time_utc", "origin_time_utc", "forecast_origin_time"):
        if column in frame:
            frame[column] = pd.to_datetime(frame[column], utc=True)
    if "created_at" in frame:
        frame = frame.loc[frame["created_at"] != TEST_ROW]
    return frame.reset_index(drop=True)


def load() -> tuple[dict, dict]:
    manifest = json.loads(git("show", f"{BRANCH}:manifest.json"))
    manifest["commit"] = git("rev-parse", BRANCH).strip()
    return {name: read_csv(name) for name in FILES}, manifest


# ---------- small helpers

def share(part: int, whole: int) -> str:
    """"62.5% (5 of 8)", always with the sample size."""
    if whole == 0:
        return "no data (0 of 0)"
    return f"{part / whole:.1%} ({part} of {whole})"


def seconds(values: pd.Series, q: float) -> str:
    """A latency percentile in seconds, with the sample size."""
    if values.empty:
        return "no data (n=0)"
    return f"{np.percentile(values, q) / 1000:.2f} s (n={len(values)})"


def table(header: list[str], rows: list[list]) -> list[str]:
    if not rows:
        return ["(no rows)", ""]
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(str(cell) for cell in row) + " |" for row in rows]
    return lines + [""]


def span(frame: pd.DataFrame, column: str = "created_at") -> str:
    if frame.empty:
        return "no rows"
    return f"{frame[column].min():%Y-%m-%d %H:%M} to {frame[column].max():%Y-%m-%d %H:%M} UTC"


def delivered(calls: pd.DataFrame) -> pd.DataFrame:
    return calls.loc[calls["status"].isin(DELIVERED)]


# ---------- 1 and 2: LLM calls and failures

def llm_section(calls: pd.DataFrame) -> list[str]:
    answers = delivered(calls)
    failed = calls.loc[calls["status"] == "failed"]
    lines = ["## 1. LLM calls", ""]
    lines += [
        f"- Attempts logged: {len(calls)}",
        f"- Calls (delivered answers): {len(answers)}: "
        f"success {int((answers['status'] == 'success').sum())}, "
        f"fallback_template {int((answers['status'] == 'fallback_template').sum())}",
        f"- Failed attempts: {len(failed)} of {len(calls)} attempts "
        f"(a failed attempt is retried at the next level, so it is not a call)",
        f"- Window: {span(calls)}",
        "",
        "Per model (latency is of successful attempts only, n shown; a small n makes "
        "the 95th percentile close to the maximum):",
        "",
    ]
    rows = []
    for model, part in calls.groupby("model"):
        ok = part.loc[part["status"] == "success"]
        rows.append([model, len(part), len(ok), int((part["status"] == "failed").sum()),
                     int((part["status"] == "fallback_template").sum()),
                     seconds(ok["latency_ms"], 50), seconds(ok["latency_ms"], 95)])
    lines += table(["Model", "Attempts", "Success", "Failed", "Template", "Median latency", "p95 latency"], rows)
    lines += ["Share of calls by the fallback level that answered "
              "(0 first model, 1 second model, 3 template):", ""]
    levels = sorted(set(answers["fallback_level"]) | {0, 1, 3})
    lines += table(["Level", "Share of calls"],
                   [[level, share(int((answers["fallback_level"] == level).sum()), len(answers))]
                    for level in levels])
    return lines


def failure_section(failed: pd.DataFrame, shown: int = 15) -> list[str]:
    errors = failed.loc[failed["status"] == "failed"].sort_values("created_at", ascending=False)
    lines = ["## 2. Failed calls", ""]
    lines += [f"- Failed attempts in the snapshot: {len(errors)} "
              f"(rows of the failure log, which also holds {len(failed) - len(errors)} template rows)",
              f"- Window: {span(failed)}", ""]
    if errors.empty:
        return lines + ["No failed attempts in the snapshot.", ""]
    category = errors["error"].fillna("not recorded").str.split(":").str[0]
    lines += table(["Error category", "Count"],
                   [[name, f"{count} of {len(errors)}"] for name, count in category.value_counts().items()])
    lines += [f"Most recent first (up to {shown} of {len(errors)}):", ""]
    lines += table(["Time (UTC)", "Agent", "Model", "Error"],
                   [[f"{r.created_at:%Y-%m-%d %H:%M}", r.agent, r.model, category[i]]
                    for i, r in errors.head(shown).iterrows()])
    return lines


# ---------- 3: alerts

def alert_wording(alerts: pd.DataFrame, calls: pd.DataFrame) -> pd.Series:
    """"LLM", "template" or "unknown" for each alert, from the alert agent's call at that time."""
    answers = delivered(calls).loc[lambda t: t["agent"] == "alert_agent"]
    words = []
    for when in alerts["created_at"]:
        gap = (answers["created_at"] - when).abs().dt.total_seconds()
        near = answers.loc[gap <= MATCH_SECONDS]
        if near.empty:
            words.append("unknown")
        else:
            words.append("template" if near.iloc[0]["status"] == "fallback_template" else "LLM")
    return pd.Series(words, index=alerts.index)


def alert_section(alerts: pd.DataFrame, calls: pd.DataFrame) -> list[str]:
    lines = ["## 3. Alerts", "", f"- Alerts created: {len(alerts)}", f"- Window: {span(alerts)}", ""]
    if alerts.empty:
        return lines + ["No alerts in the snapshot.", ""]
    levels = ("info", "warning", "severe")
    rows = []
    for metric, part in alerts.groupby("metric"):
        rows.append([metric, len(part)] + [int((part["level"] == level).sum()) for level in levels])
    rows.append(["all", len(alerts)] + [int((alerts["level"] == level).sum()) for level in levels])
    lines += table(["Metric", "Alerts", *levels], rows)
    wording = alert_wording(alerts, calls)
    lines += ["Wording, matched by time to the alert agent's call "
              f"(within {MATCH_SECONDS} s; the snapshot has no wording column):", ""]
    lines += table(["Wording", "Alerts"],
                   [[name, share(int((wording == name).sum()), len(alerts))]
                    for name in ("LLM", "template", "unknown")])
    return lines


# ---------- 4: alert quality

def parse_alert(row) -> dict | None:
    """Limit, direction and hour window of an alert, from its reason and hours text."""
    limit = re.search(r"limit is ([\d.]+)", row["reason"])
    times = re.match(r"(\w{3}) (\d\d):(\d\d)(?: to (\w{3}) (\d\d):(\d\d))?$", row["hours"])
    if not limit or not times:
        return None
    first = (times.group(1), int(times.group(2)), int(times.group(3)))
    last = first if times.group(4) is None else (times.group(4), int(times.group(5)), int(times.group(6)))
    made = row["created_at"].tz_convert(TIMEZONE)

    def next_time(name, hour, minute, not_before):
        # The hours text has a weekday and a time but no date: take the first match.
        for days in range(-2, 5):
            day = (made.normalize() + pd.Timedelta(days=days)).replace(hour=hour, minute=minute)
            if WEEKDAYS[day.weekday()] == name and day >= not_before:
                return day

    start = next_time(*first, not_before=made - pd.Timedelta(hours=12))
    end = next_time(*last, not_before=start)
    return {"limit": float(limit.group(1)), "below": "or lower" in row["reason"],
            "start": start.tz_convert("UTC"), "end": end.tz_convert("UTC")}


def actual_values(history: pd.DataFrame) -> dict:
    """The measured value of each metric and hour in the snapshot's past forecasts."""
    known = history.dropna(subset=["actual_value"]).drop_duplicates(["metric", "target_time_utc"], keep="last")
    return {(r.metric, r.target_time_utc): r.actual_value for r in known.itertuples()}


def check_alert(row, actuals: dict, first_actual, last_actual) -> dict:
    """"hit", "miss" or "not checkable" (with the reason) for one alert."""
    window = parse_alert(row)
    if window is None:
        return {"result": "not checkable", "why": "alert text not understood", "seen": 0, "hours": 0}
    hours = pd.date_range(window["start"], window["end"], freq="h")
    values = []
    for hour in hours:
        value = actuals.get((row["metric"], hour))
        if value is None:
            continue
        # AQI and UV are rounded to a whole number first, as the rules do.
        values.append(math.floor(value + 0.5) if row["metric"] in ("aqi", "uv_index") else value)
    reached = [v <= window["limit"] if window["below"] else v >= window["limit"] for v in values]
    result = {"seen": len(values), "hours": len(hours), "why": ""}
    if any(reached):
        result["result"] = "hit"
    elif len(values) == len(hours):
        result["result"] = "miss"
    else:
        result["result"] = "not checkable"
        old = first_actual is None or window["start"] < first_actual
        result["why"] = ("window starts before the snapshot's actuals" if old
                         else "window not fully observed yet")
    return result


def quality_section(alerts: pd.DataFrame, history: pd.DataFrame) -> list[str]:
    lines = ["## 4. Alert quality", "",
             "An alert is a hit when the measured value (the ledger's `actual_value`) reached "
             "the alert's limit in at least one hour of the alert's window. It is a miss when "
             "every hour of the window has an actual and none reached the limit. Otherwise it "
             "is not checkable yet. Rain alerts are judged on the hourly amount only; their "
             "rain probability condition is not checked.", ""]
    actuals = actual_values(history)
    if not actuals or alerts.empty:
        return lines + ["No alerts or no actual values in the snapshot, nothing to check.", ""]
    times = [t for _, t in actuals]
    first, last = min(times), max(times)
    lines += [f"- Actual values available: {len(actuals)} metric-hours, "
              f"{first:%Y-%m-%d %H:%M} to {last:%Y-%m-%d %H:%M} UTC "
              f"(the snapshot keeps only the last 48 hours of actuals)", ""]
    checks = pd.DataFrame([check_alert(row, actuals, first, last) for _, row in alerts.iterrows()],
                          index=alerts.index)
    counts = checks["result"].value_counts()
    hits, misses = int(counts.get("hit", 0)), int(counts.get("miss", 0))
    lines += table(["Result", "Alerts"],
                   [[name, share(int(counts.get(name, 0)), len(alerts))]
                    for name in ("hit", "miss", "not checkable")])
    reasons = checks.loc[checks["result"] == "not checkable", "why"].value_counts()
    if len(reasons):
        lines += ["Not checkable, by reason: " + "; ".join(f"{why} ({n})" for why, n in reasons.items()), ""]
    rows = []
    for metric, part in alerts.groupby("metric"):
        mine = checks.loc[part.index, "result"]
        rows.append([metric, len(part), int((mine == "hit").sum()), int((mine == "miss").sum()),
                     int((mine == "not checkable").sum())])
    lines += table(["Metric", "Alerts", "Hit", "Miss", "Not checkable"], rows)
    lines += ["Limits: alerts come every 3 hours and one weather event raises several nearly "
              "identical alerts, so these are not independent samples.", ""]
    if hits + misses < MIN_ALERTS:
        lines += [f"Too few checked alerts ({hits + misses}; at least {MIN_ALERTS} wanted) to "
                  "draw any conclusion about alert quality. These are counts only.", ""]
    else:
        lines += [f"Of {hits + misses} checked alerts, {share(hits, hits + misses)} were hits.", ""]
    return lines


# ---------- 5: weather reports

def report_section(reports: pd.DataFrame, calls: pd.DataFrame, failed: pd.DataFrame) -> list[str]:
    answers = delivered(calls).loc[lambda t: t["agent"] == "report_agent"]
    from_model = int((answers["status"] == "success").sum())
    template = int((answers["status"] == "fallback_template").sum())
    rejected = failed.loc[(failed["agent"] == "report_agent")
                          & failed["error"].fillna("").str.startswith("SanityCheckFailed")]
    lines = ["## 5. Weather reports", "",
             f"- Reports in the snapshot: {len(reports)} (it keeps only the newest report, so this "
             "does not count the reports written so far)",
             f"- Reports counted from the report agent's calls: {len(answers)} ({span(answers)})",
             f"- The model's answer was accepted by the sanity check: "
             f"{share(from_model - len(rejected), len(answers))}",
             f"- Rejected by the sanity check and replaced by the template: {share(len(rejected), len(answers))}",
             f"- Template because every model attempt failed: {share(template, len(answers))}",
             f"- Template in total: {share(template + len(rejected), len(answers))}", "",
             "The call log counts a rejected model answer as a success, so rejected reports are "
             "taken from failure rows that start with SanityCheckFailed. The failure log has a row "
             "only when something went wrong, and the snapshot keeps 7 days of it.", ""]
    return lines


# ---------- 6: drift

def drift_section(events: pd.DataFrame) -> list[str]:
    lines = ["## 6. Drift", "", f"- Statistics logged: {len(events)}", f"- Window: {span(events)}", ""]
    if events.empty:
        return lines + ["No drift rows in the snapshot.", ""]
    events = events.assign(type=np.where(events["kind"] == "model_error_ratio", "model", "data"))
    skipped = events["window_description"].fillna("").str.contains("not enough data")
    triggered = events["triggered"].astype(str) == "True"
    rows = []
    for name, part in events.groupby("type"):
        rows.append([name, len(part), int(triggered[part.index].sum()), int(skipped[part.index].sum())])
    lines += table(["Type", "Statistics", "Triggered", "Skipped (not enough data)"], rows)
    rows = []
    for (kind, metric), part in events.groupby(["kind", "metric"]):
        limits = sorted(part["threshold"].dropna().unique())
        rows.append([kind, metric, len(part), int(triggered[part.index].sum()),
                     ", ".join(f"{v:g}" for v in limits[:4]) + (" ..." if len(limits) > 4 else "")])
    lines += ["Per check and metric, with the thresholds stored in the rows (more than one value "
              "means the thresholds changed inside the window):", ""]
    lines += table(["Check", "Metric", "Statistics", "Triggered", "Thresholds"], rows)
    actions = events["action"].fillna("not recorded").value_counts()
    asked = int(events["action"].fillna("").eq("train_requested").sum())
    lines += [f"- Requested training: {share(asked, len(events))} of statistics",
              "- Actions: " + ", ".join(f"{name} ({n})" for name, n in actions.items()), ""]
    return lines


# ---------- the whole report

def build(frames: dict, manifest: dict) -> str:
    calls, failed = frames["agent_calls"], frames["failed_calls"]
    lines = [
        "# Agent performance",
        "",
        f"Snapshot exported {manifest['exported_at']} (branch dashboard-data, "
        f"commit {manifest['commit'][:7]}). Generated by `scripts/agent_performance.py`.",
        "",
        "Covered date ranges (UTC), by table:",
        "",
        *table(["Table", "Rows", "From to"],
               [[name, len(frame), span(frame, "created_at" if "created_at" in frame else "target_time_utc")]
                for name, frame in frames.items()]),
        "Limits: the snapshot holds only the most recent rows (about 7 days of calls and alerts, "
        "30 days of drift, 48 hours of actuals), and the agents have been running for only a "
        "few days. Every number is for that window and the samples are small. "
        "Nothing here was read from Hopsworks.",
        "",
        *llm_section(calls), *failure_section(failed), *alert_section(frames["alerts"], calls),
        *quality_section(frames["alerts"], frames["forecast_history"]),
        *report_section(frames["weather_report"], calls, failed), *drift_section(frames["drift_events"]),
    ]
    return "\n".join(lines).rstrip() + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--no-fetch", action="store_true", help="use the branch as last fetched")
    parser.add_argument("--out", type=Path, default=DOC)
    arguments = parser.parse_args()
    if not arguments.no_fetch:
        git("fetch", "origin", "dashboard-data")
    frames, manifest = load()
    text = build(frames, manifest)
    sys.stdout.reconfigure(encoding="utf-8")
    print(text)
    arguments.out.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()

"""Run the four agents once: forecast, alert, weather report, drift.

--dry-run writes nothing to the Feature Store and prints what it would write.
LLM calls are made in a normal run; in a dry run only with --with-llm.
--no-llm never calls a model: alerts and the report use their templates.
"""

import argparse
import logging
import os
import sys
import time
import uuid

import pandas as pd

from agentweather.agents import live
from agentweather.agents.graph import build_graph
from agentweather.agents.logbuffer import LogBuffer
from agentweather.forecast import wide_table


SAMPLE_ROWS = 3


# The text tables are printed whole; the numeric ones only as a sample.
FULL_TABLES = ("alert_log", "weather_report_log", "agent_call_log", "agent_failure_log")


def dry_run_text(log: LogBuffer) -> str:
    lines = ["Rows that a normal run would write (nothing was written):"]
    for name, rows in log.rows.items():
        if not rows:
            continue
        shown = rows if name in FULL_TABLES else rows[:SAMPLE_ROWS]
        lines.append(f"\n{name}: {len(rows)} row(s); showing {len(shown)}:")
        for row in shown:
            lines.append("  " + str(row))
    return "\n".join(lines)


def summary_text(final: dict, log_counts: dict, writes: dict, seconds: float, dry_run: bool) -> str:
    report = final.get("report") or {}
    lines = [
        "## Agents run" + (" (dry run, nothing written)" if dry_run else ""),
        "",
        f"- Run {final['run_id']}, {seconds:.0f} s.",
        f"- Forecast: {'made' if 'forecast' in final else 'NOT made'}"
        + (f", origin {pd.Timestamp(final['forecast']['origin_time_utc'].max()):%Y-%m-%d %H:%M} UTC."
           if "forecast" in final else "."),
        f"- Alerts: {len(final.get('alerts') or [])}.",
        f"- Report: {report.get('provider', '-')} {report.get('model', '')}, "
        f"fallback level {report.get('fallback_level', '-')}.",
        f"- Drift rows: {len(final.get('drift') or [])}, triggered "
        f"{sum(r['triggered'] for r in final.get('drift') or [])}; "
        f"train_needed {str(bool(final.get('train_needed'))).lower()}.",
        f"- Rows by table: {log_counts or 'none'}.",
    ]
    for name, (rows, written, took) in writes.items():
        lines.append(f"- Write {name}: {rows} row(s), {'ok' if written else 'FAILED (kept in logs/)'}, {took:.0f} s.")
    failed = failed_writes(writes)
    if failed:
        kept = sum(failed.values())
        lines.append(
            f"- WRITES FAILED for: {', '.join(f'{name} ({rows} rows)' for name, rows in failed.items())}. "
            f"{kept} row(s) were kept in logs/ on this machine; on a GitHub runner they are lost "
            "unless the workflow uploads the folder.")
    drift = triggered_drift(final)
    if drift:
        lines.append("- Drift triggered: " + "; ".join(drift) + ".")
    lines.append(f"- Problems: {'; '.join(final.get('problems', [])) or 'none'}.")
    return "\n".join(lines) + "\n"


def failed_writes(writes: dict) -> dict:
    """Tables whose write failed, with the number of rows kept in logs/."""
    return {name: rows for name, (rows, written, _) in writes.items() if not written}


def triggered_drift(final: dict) -> list[str]:
    """One short text per triggered drift row: metric, type and score."""
    return [f"{row['metric']} ({row['kind']}) {row['statistic_name']} {row['statistic']:.3f} "
            f"over {row['threshold']:g}"
            for row in final.get("drift") or [] if row["triggered"]]


def github_outputs(summary: str, train_needed: bool) -> None:
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(summary)
    if path := os.environ.get("GITHUB_OUTPUT"):
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(f"train_needed={str(train_needed).lower()}\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="write nothing to the Feature Store")
    parser.add_argument("--no-llm", action="store_true", help="templates only, no model calls")
    parser.add_argument("--with-llm", action="store_true", help="allow model calls in a dry run")
    arguments = parser.parse_args()
    # Model text can hold characters a Windows console encoding cannot print.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    use_llm = not arguments.no_llm and (not arguments.dry_run or arguments.with_llm)

    started = time.perf_counter()
    log = LogBuffer()
    deps, write = live.build(log, use_llm=use_llm)
    start = int(time.time())
    final = {"run_id": f"run-{start}", "problems": []}
    writes: dict = {}
    counts: dict = {}
    try:
        final = build_graph(deps).invoke({"run_id": final["run_id"], "started_at": start, "problems": []})
    finally:
        counts = log.counts()
        if arguments.dry_run:
            print(dry_run_text(log))
        else:
            writes = log.flush(write)
    if "forecast" in final:
        print(wide_table(final["forecast"]).to_string())
    summary = summary_text(final, counts, writes, time.perf_counter() - started, arguments.dry_run)
    print("\n" + summary)
    github_outputs(summary, bool(final.get("train_needed")))
    failed = failed_writes(writes)
    if failed:
        print(f"::error::Feature Store writes failed for {', '.join(failed)}; "
              f"{sum(failed.values())} row(s) kept in logs/")
    # No forecast means ingestion is behind or a model failed: show the run as failed.
    # So does a failed write, which a dry run never makes.
    return 0 if "forecast" in final and not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())

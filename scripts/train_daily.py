"""Train the candidates, compare them with the registered champions, register winners."""

import argparse
import os
import time
from pathlib import Path

import pandas as pd

from agentweather import model_config as config
from agentweather import training
from agentweather.config import TARGET_COLUMNS
from agentweather.forecast import model_name
from agentweather.registry import HopsworksModelStore, decide, load_card


DOC_PATH = Path(__file__).resolve().parents[1] / "docs" / "model_registry.md"
MAX_DATA_AGE = pd.Timedelta(hours=6)


def check_freshness(frame: pd.DataFrame, now: pd.Timestamp | None = None) -> None:
    """Stop before training if ingestion has fallen behind."""
    now = pd.Timestamp.now(tz="UTC") if now is None else now
    newest = frame["timestamp_utc"].max()
    if pd.isna(newest) or now - newest > MAX_DATA_AGE:
        hours = MAX_DATA_AGE / pd.Timedelta(hours=1)
        raise SystemExit(
            f"Stale data: the newest row in karachi_features v2 is {newest}, more than "
            f"{hours:.0f} hours before {now:%Y-%m-%d %H:%M} UTC. Nothing was trained or "
            "registered. Check the hourly ingestion."
        )


def window_lines(run) -> list[str]:
    lines = []
    for days, window in sorted({w.days: w for w in run.windows.values()}.items()):
        columns = ", ".join(c for c, w in run.windows.items() if w.days == days)
        lines.append(
            f"{days} day window: train rows {len(window.train):,}, validation rows "
            f"{len(window.validation):,}, wet rows {window.wet_rows} ({columns})."
        )
    return lines


def summary_text(run, decisions, newest: pd.Timestamp, dry_run: bool) -> str:
    lines = [
        "## Daily training" + (" (dry run, nothing registered)" if dry_run else ""),
        "",
        f"Newest feature row: {newest:%Y-%m-%d %H:%M} UTC.",
        "",
        *[f"- {line}" for line in window_lines(run)],
        "",
        *decision_table(decisions),
    ]
    return "\n".join(lines) + "\n"


def write_summary(text: str) -> None:
    """GitHub shows this file on the run page. Outside GitHub there is none."""
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as summary:
            summary.write(text)


def number(value) -> str:
    return "-" if value is None or pd.isna(value) else f"{value:.4f}"


def results_table(results: pd.DataFrame) -> list[str]:
    lines = [
        "| Target | Family | RMSE | MAE | R2 | beats all three | eligible | champion |",
        "|---|---|---:|---:|---:|---|---|---|",
    ]
    for row in results.itertuples():
        flags = [
            "" if row.family == "baseline" else ("yes" if value else "no")
            for value in (row.beats_all, row.eligible)
        ]
        lines.append(
            f"| `{row.target}` | {row.family} | {number(row.rmse)} | {number(row.mae)} | "
            f"{number(row.r2)} | {flags[0]} | {flags[1]} | "
            f"{'yes' if row.champion else ''} |"
        )
    return lines


def decision_table(decisions) -> list[str]:
    lines = [
        "| Target | Rows | Wet rows | Registered | Old RMSE | Candidate | New RMSE | Action "
        "| Reason | Version | Bytes |",
        "|---|---:|---:|---|---:|---|---:|---|---|---|---:|",
    ]
    for d in decisions:
        old = "-" if d.registered_version is None else f"v{d.registered_version} {d.registered_family}"
        lines.append(
            f"| `{d.target}` | {d.validation_rows} | {d.wet_rows} | {old} | "
            f"{number(d.registered_rmse)} | {d.candidate_family} | "
            f"{number(d.candidate_rmse)} | {d.action} | {d.reason} | "
            f"{'-' if d.version_after is None else d.version_after} | "
            f"{'-' if d.artifact_bytes is None else d.artifact_bytes} |"
        )
    return lines


def scored_hours() -> str:
    if config.SCORING_HOURS is None:
        return "every hour"
    return ", ".join(f"{hour:02d}" for hour in config.SCORING_HOURS) + " UTC"


def wet_window_section(run) -> list[str]:
    rows = training.training_frame(run.frame)
    newest = rows["timestamp_utc"].iloc[-1]
    lines = [
        "## Rain targets: minimum wet hours (proposed)",
        "",
        f"`precip_mm` and `precip_prob` are zero in most hours. Their window starts at "
        f"{config.VALIDATION_DAYS} days and is stretched back, up to "
        f"{config.MAX_VALIDATION_DAYS} days, until it has {config.MIN_WET_ROWS} wet hours "
        "(precip_mm above 0). Training then ends before that longer window. If even the "
        "longest window has fewer, the registered champion is kept.",
        "",
        f"The value {config.MIN_WET_ROWS} is **proposed**, from the data below. An RMSE on a "
        "handful of wet hours is decided by one or two showers. A higher minimum would "
        "cover more rain days but take more rows out of training and be out of reach "
        "for more of the dry season.",
        "",
        "| Days back | Rows | Wet hours | Days with rain |",
        "|---:|---:|---:|---:|",
    ]
    for days in (30, 60, 90, 105, 120, 180):
        part = rows.loc[rows["timestamp_utc"] > newest - pd.Timedelta(days=days)]
        wet = part.loc[part["target_precip_mm"] > 0]
        lines.append(
            f"| {days} | {len(part):,} | {len(wet)} | {wet['timestamp_utc'].dt.date.nunique()} |"
        )
    window = run.windows["precip_mm"]
    lines += [
        "",
        f"This run used {window.days} days: {len(window.validation):,} rows, "
        f"{window.wet_rows} wet.",
        "",
    ]
    return lines


def registry_document(store, run) -> str:
    lines = [
        "# Model registry",
        "",
        "Generated by `python scripts/train_daily.py`. Do not edit by hand.",
        "",
        "## Rule",
        "",
        f"Validation is the last {config.VALIDATION_DAYS} days with a target (longer for "
        f"rain, see below), scored at {scored_hours()}. Every family, SARIMAX included,",
        "is scored on the same rows.",
        "The champion is the lowest RMSE among the candidates that beat the baseline,",
        "otherwise the baseline. It replaces the registered model only if its RMSE on the",
        f"same rows is at least {config.REPLACEMENT_MARGIN:.0%} lower.",
        "",
        "## Current champions",
        "",
        "Metrics are those of the run that registered the version.",
        "",
        "| Target | Model | Family | Version | RMSE | MAE | R2 | Baseline RMSE | "
        "Baseline MAE | Baseline R2 | Validation window (UTC) | Bytes |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|---:|",
    ]
    retained = []
    for column in TARGET_COLUMNS:
        found = load_card(store, model_name(column))
        if found is None:
            lines.append(f"| `{column}` | not registered | | | | | | | | | | |")
            continue
        version, card, size = found
        own, base = card["validation_metrics"], card["baseline_metrics"]
        window = card["validation_window"]
        if card["baseline_retained"]:
            retained.append(f"`{column}`")
        lines.append(
            f"| `{column}` | {model_name(column)} | {card['family']} | {version} | "
            + " | ".join(number(values[m]) for values in (own, base) for m in ("rmse", "mae", "r2"))
            + f" | {window['first'][:10]} to {window['last'][:10]} | {size} |"
        )
    lines += ["", *wet_window_section(run)]
    lines += [
        "Targets where the baseline was retained: " + (", ".join(retained) or "none") + ".",
        "",
        "A dash means the value is undefined, which happens to R2 when the target never",
        "changed during the validation window.",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="write nothing to the registry")
    arguments = parser.parse_args()

    started = time.perf_counter()
    frame = training.read_features()
    read_seconds = time.perf_counter() - started
    check_freshness(frame)
    run = training.train_candidates(frame)
    training.save_candidates(run)

    print(f"Read {len(frame):,} rows in {read_seconds:.0f} s, newest {frame['timestamp_utc'].max()}.")
    print("\n".join(window_lines(run)))
    print()
    print("\n".join(results_table(run.results)))
    print("\nSeconds per family: " + ", ".join(f"{k} {v:.0f}" for k, v in run.seconds.items()))

    store = HopsworksModelStore()
    decisions = decide(run, store, dry_run=arguments.dry_run)
    print("\n" + ("Planned decisions (dry run):" if arguments.dry_run else "Decisions:"))
    print("\n".join(decision_table(decisions)))
    if not arguments.dry_run:
        DOC_PATH.write_text(registry_document(store, run), encoding="utf-8")
    write_summary(summary_text(run, decisions, frame["timestamp_utc"].max(), arguments.dry_run))
    print(f"\nTotal {time.perf_counter() - started:.0f} s.")


if __name__ == "__main__":
    main()

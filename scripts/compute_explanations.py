"""SHAP and LIME explanations of the registered champions, written to `explanations`.

The newest feature row is the origin: SHAP importance is averaged over the last
168 origin rows, LIME explains the newest row. Ids come from the origin, so
running this twice for the same data replaces rows instead of adding them.
--dry-run prints what would be written and writes nothing.
"""

import argparse
import logging
import os
import sys
import time

import pandas as pd

from agentweather import logstore, training
from agentweather.config import TARGET_COLUMNS
from agentweather.explain import table
from agentweather.explain.compute import explain_champion
from agentweather.registry import load_champions


SAMPLE_ROWS = 3


def describe(rows: list[dict]) -> str:
    frame = pd.DataFrame(rows)
    counts = frame.groupby(["metric", "method", "scope", "unit"]).size().rename("rows").reset_index()
    lines = ["Rows by metric and method:", counts.to_string(index=False), ""]
    for (metric, method), part in frame.groupby(["metric", "method"], sort=False):
        top = part.sort_values("rank").head(SAMPLE_ROWS)
        lines.append(f"{metric} / {method} (fit_score {part['fit_score'].iloc[0]}): "
                     + "; ".join(f"{r.feature} {r.importance:.4g}" for r in top.itertuples()))
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="write nothing")
    parser.add_argument("--targets", nargs="*", default=list(TARGET_COLUMNS))
    arguments = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    started = time.perf_counter()
    frame = training.read_features()
    champions = load_champions()
    created_at = int(time.time())
    rows, seconds = [], {}
    for target in arguments.targets:
        champion = champions[target]
        begin = time.perf_counter()
        found = explain_champion(target, champion.predictor, champion.version, frame, created_at)
        seconds[target] = time.perf_counter() - begin
        print(f"{target}: {champion.family} v{champion.version}, {len(found)} rows, "
              f"{seconds[target]:.1f} s", flush=True)
        rows += found

    print("\n" + (describe(rows) if rows else "No rows."))
    written = None
    if rows and not arguments.dry_run:
        begin = time.perf_counter()
        written = logstore.write_rows(table.NAME, rows)
        print(f"\nWrote {len(rows)} rows to {table.NAME}: {'ok' if written else 'FAILED (kept in logs/)'}, "
              f"{time.perf_counter() - begin:.0f} s.")
    summary = (f"## Explanations{' (dry run)' if arguments.dry_run else ''}\n\n"
               f"- {len(rows)} rows for {len(seconds)} targets, {time.perf_counter() - started:.0f} s.\n"
               f"- Written: {written}.\n")
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(summary)
    return 0 if rows and written is not False else 1


if __name__ == "__main__":
    raise SystemExit(main())

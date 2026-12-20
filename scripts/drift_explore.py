"""How large PSI, KS and the error ratio are week to week in two years of history.

Each week is compared with the week before it. Reads the local copy of
karachi_features (--refresh reads the Feature Store).
"""

import argparse

import pandas as pd

from agentweather import drift
from agentweather.config import TARGET_COLUMNS
from agentweather.sources._common import TIME_COLUMN
from agentweather.store import load_features


INPUTS = (*TARGET_COLUMNS, "pm2_5_ug_m3", "pm10_ug_m3")
HOURS = 168
WINTER = (12, 1, 2)
CANDIDATES = {"psi": (0.25, 1.0, 3.0), "ks": (0.3, 0.5, 0.7), "ratio": (1.25, 1.5, 2.0)}


def weekly_drift(frame: pd.DataFrame) -> pd.DataFrame:
    """One row per week and input, comparing whole weeks only."""
    parts = []
    for start in range(HOURS, len(frame) - HOURS + 1, HOURS):
        week = frame.iloc[start : start + HOURS]
        found = drift.data_drift(frame.iloc[start - HOURS : start], week, INPUTS)
        found["week"] = week[TIME_COLUMN].iloc[0]
        parts.append(found)
    return pd.concat(parts, ignore_index=True)


def weekly_ratios(frame: pd.DataFrame) -> pd.DataFrame:
    """The naive forecast (the value 24 hours earlier): week RMSE over the four weeks before.

    A stand-in for the champions, which have no error history yet.
    """
    rows = []
    for start in range(5 * HOURS, len(frame) - HOURS + 1, HOURS):
        for column in TARGET_COLUMNS:
            actual, predicted = frame[column], frame[column].shift(24)
            before = slice(start - 4 * HOURS, start)
            week = slice(start, start + HOURS)
            base = drift.rmse(actual.iloc[before], predicted.iloc[before],
                              circular=column == "wind_dir")
            if base > 0:
                rows.append({
                    "feature": column, "week": frame[TIME_COLUMN].iloc[start],
                    "ratio": drift.error_ratio(actual.iloc[week], predicted.iloc[week], base, column),
                })
    return pd.DataFrame(rows)


def summary(table: pd.DataFrame, value: str) -> pd.DataFrame:
    def percentiles(rows):
        grouped = rows.groupby("feature", sort=False)[value]
        return grouped.quantile([0.5, 0.95, 0.99]).unstack().set_axis(
            ["median", "p95", "p99"], axis=1
        )

    winter = table.loc[table["week"].dt.month.isin(WINTER)]
    return percentiles(table).join(percentiles(winter).add_prefix("winter_")).round(3)


def alarm_rates(table: pd.DataFrame, value: str) -> str:
    """For each candidate: share of checks above it, and of weeks with any above it."""
    lines = []
    for limit in CANDIDATES[value]:
        above = table[value] > limit
        weeks = above.groupby(table["week"]).any()
        lines.append(f"{value} > {limit}: {above.mean():.1%} of checks, "
                     f"{weeks.mean():.1%} of weeks have at least one")
    return "\n".join(lines)


def own_limit_rates(table: pd.DataFrame, value: str, level: float) -> str:
    """As alarm_rates, with each variable's own percentile of history as its limit."""
    limits = table.groupby("feature")[value].quantile(level)
    above = table[value] > table["feature"].map(limits)
    weeks = above.groupby(table["week"]).any()
    return (f"{value} > own p{level * 100:g}: {above.mean():.1%} of checks, "
            f"{weeks.mean():.1%} of weeks have at least one")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true")
    frame = load_features(refresh=parser.parse_args().refresh)
    steps = frame[TIME_COLUMN].diff().dropna().unique()
    if len(steps) != 1:
        raise SystemExit("The history has gaps; weeks would not line up.")

    found = weekly_drift(frame)
    ratios = weekly_ratios(frame)
    print(f"Rows {len(frame)}, {frame[TIME_COLUMN].min():%Y-%m-%d} to "
          f"{frame[TIME_COLUMN].max():%Y-%m-%d} UTC, {found['week'].nunique()} week pairs, "
          f"winter = months {WINTER}.")
    for value, table in (("psi", found), ("ks", found), ("ratio", ratios)):
        print(f"\n{value.upper()}\n{summary(table, value).to_string()}")
        print(alarm_rates(table, value))
        for level in (0.95, 0.99):
            print(own_limit_rates(table, value, level))


if __name__ == "__main__":
    main()

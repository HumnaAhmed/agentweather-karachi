import contextlib
import io
import logging
import sys

import numpy as np
import pandas as pd

from agentweather.baseline import circular_difference
from agentweather.config import TARGET_COLUMNS
from agentweather.sources._common import TIME_COLUMN
from agentweather.store import (
    FEATURE_GROUP_VERSION,
    FEATURES_GROUP,
    OBSERVATIONS_GROUP,
    read_groups,
)


HORIZON = pd.Timedelta(hours=24)


def find_gaps(timestamps: pd.Series) -> list[tuple[pd.Timestamp, pd.Timestamp, int]]:
    present = pd.DatetimeIndex(timestamps).drop_duplicates().sort_values()
    expected = pd.date_range(present[0], present[-1], freq="h")
    missing = expected.difference(present)
    if missing.empty:
        return []

    hour = pd.Timedelta(hours=1)
    starts = np.flatnonzero(np.r_[True, np.diff(missing) != hour])
    ends = np.r_[starts[1:] - 1, len(missing) - 1]
    return [
        (missing[start], missing[end], int(end - start + 1))
        for start, end in zip(starts, ends)
    ]


def check_targets(frame: pd.DataFrame) -> dict[str, object]:
    """Check target columns against the newest timestamp in the frame."""
    data = frame.drop_duplicates(TIME_COLUMN).set_index(TIME_COLUMN).sort_index()
    targets = [f"target_{column}" for column in TARGET_COLUMNS]
    newest = data.index[-1]
    old = data.index <= newest - HORIZON

    empty_old = data.index[old & data[targets].isna().any(axis=1).to_numpy()]
    recent = data.loc[~old]
    later = data.reindex(data.index + HORIZON)
    stale = np.zeros(len(data), dtype=bool)
    for column in TARGET_COLUMNS:
        target = data[f"target_{column}"].to_numpy(dtype=float)
        actual = later[column].to_numpy(dtype=float)
        both = ~np.isnan(target) & ~np.isnan(actual)
        if column == "wind_dir":
            # 0 and 360 are the same direction, and wind_dir is stored in whole degrees.
            same = np.abs(circular_difference(target, actual)) <= 0.5001
        else:
            same = np.isclose(target, actual, rtol=0, atol=1e-6)
        stale |= both & ~same

    return {
        "empty_old": empty_old,
        "old_forecast_flags": int(data.loc[old, "is_forecast_row"].sum()),
        "recent_rows": len(recent),
        "recent_with_target": int(recent[targets].notna().any(axis=1).sum()),
        "recent_not_flagged": int((~recent["is_forecast_row"].astype(bool)).sum()),
        "stale": data.index[stale],
    }


def describe(name: str, frame: pd.DataFrame) -> list[str]:
    timestamps = frame[TIME_COLUMN]
    gaps = find_gaps(timestamps)
    lines = [
        f"{name} v{FEATURE_GROUP_VERSION}: rows={len(frame)}",
        f"  first={timestamps.min():%Y-%m-%d %H:%M} last={timestamps.max():%Y-%m-%d %H:%M} (UTC)",
        f"  duplicate_timestamps={int(timestamps.duplicated().sum())}",
        f"  missing_hours={sum(length for _, _, length in gaps)} in {len(gaps)} gap(s)",
    ]
    lines += [
        f"    {start:%Y-%m-%d %H:%M} to {end:%Y-%m-%d %H:%M} ({length} h)"
        for start, end, length in gaps
    ]
    if "is_forecast_row" not in frame:
        return lines

    result = check_targets(frame)
    for label, key in (
        ("rows at least 24 h old with an empty target", "empty_old"),
        ("rows whose target differs from the value 24 h later", "stale"),
    ):
        index = result[key]
        span = f" ({index[0]:%Y-%m-%d %H:%M} to {index[-1]:%Y-%m-%d %H:%M})" if len(index) else ""
        lines.append(f"  {label}: {len(index)}{span}")
    lines += [
        f"  rows at least 24 h old still flagged is_forecast_row: {result['old_forecast_flags']}",
        f"  newest 24 h: rows={result['recent_rows']}, with a target={result['recent_with_target']}, "
        f"not flagged is_forecast_row={result['recent_not_flagged']}",
    ]
    return lines


def main() -> int:
    logging.disable(logging.CRITICAL)
    try:
        quiet = io.StringIO()
        with contextlib.redirect_stdout(quiet), contextlib.redirect_stderr(quiet):
            observations, features = read_groups()
    except Exception as error:
        print(f"Continuity check failed: {type(error).__name__}; details redacted.", file=sys.stderr)
        return 1

    for name, frame in ((OBSERVATIONS_GROUP, observations), (FEATURES_GROUP, features)):
        print("\n".join(describe(name, frame)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

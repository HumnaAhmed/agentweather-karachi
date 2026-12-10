import logging
from typing import Any

import pandas as pd

from agentweather.config import TARGET_COLUMNS
from agentweather.sources._common import TIME_COLUMN


logger = logging.getLogger(__name__)


def align_hourly(frame: pd.DataFrame) -> pd.DataFrame:
    if TIME_COLUMN not in frame.columns:
        raise ValueError(f"Input frame must contain {TIME_COLUMN!r}.")

    aligned = frame.copy(deep=True)
    timestamps = pd.to_datetime(aligned[TIME_COLUMN], utc=True, errors="coerce")
    if timestamps.isna().any():
        raise ValueError("Input frame contains invalid timestamps.")
    aligned[TIME_COLUMN] = timestamps.dt.floor("h")

    for column in TARGET_COLUMNS:
        if column not in aligned.columns:
            aligned[column] = float("nan")

    duplicate_count = int(aligned[TIME_COLUMN].duplicated(keep="last").sum())
    if duplicate_count:
        logger.warning("Removed %d duplicate hourly timestamps.", duplicate_count)
        aligned = aligned.drop_duplicates(subset=TIME_COLUMN, keep="last")

    if aligned.empty:
        return aligned.reset_index(drop=True)

    aligned = aligned.sort_values(TIME_COLUMN).set_index(TIME_COLUMN)
    complete_hours = pd.date_range(
        aligned.index.min(),
        aligned.index.max(),
        freq="h",
        tz="UTC",
    )
    return (
        aligned.reindex(complete_hours)
        .rename_axis(TIME_COLUMN)
        .reset_index()
    )


def report_gaps(frame: pd.DataFrame) -> dict[str, list[dict[str, Any]]]:
    if TIME_COLUMN not in frame.columns:
        raise ValueError(f"Input frame must contain {TIME_COLUMN!r}.")

    timestamps = pd.to_datetime(frame[TIME_COLUMN], utc=True, errors="coerce")
    if timestamps.isna().any():
        raise ValueError("Input frame contains invalid timestamps.")

    gaps: dict[str, list[dict[str, Any]]] = {}
    for column in frame.columns:
        if column == TIME_COLUMN:
            continue
        missing = frame[column].isna().to_numpy()
        column_gaps: list[dict[str, Any]] = []
        gap_start = None
        for position, is_missing in enumerate(missing):
            if is_missing and gap_start is None:
                gap_start = position
            if gap_start is not None and (
                not is_missing or position == len(missing) - 1
            ):
                gap_end = position - 1 if not is_missing else position
                column_gaps.append(
                    {
                        "start": timestamps.iloc[gap_start],
                        "end": timestamps.iloc[gap_end],
                        "length_hours": gap_end - gap_start + 1,
                    }
                )
                gap_start = None
        gaps[column] = column_gaps
    return gaps

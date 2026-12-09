import logging
import time
from collections.abc import Mapping, Sequence
from typing import Any

import pandas as pd
import requests

from agentweather.config import TARGET_COLUMNS


logger = logging.getLogger(__name__)
TIME_COLUMN = "timestamp_utc"
SUPPORT_COLUMNS = ("pm2_5_ug_m3", "pm10_ug_m3")
FRAME_COLUMNS = (TIME_COLUMN, *TARGET_COLUMNS, *SUPPORT_COLUMNS)
RETRYABLE_STATUSES = {429, 500, 502, 503, 504}


def empty_frame() -> pd.DataFrame:
    data = {
        TIME_COLUMN: pd.Series(dtype="datetime64[ns, UTC]"),
        **{
            column: pd.Series(dtype="float64")
            for column in (*TARGET_COLUMNS, *SUPPORT_COLUMNS)
        },
    }
    return pd.DataFrame(data, columns=FRAME_COLUMNS)


def make_hourly_frame(
    times: Sequence[Any],
    values: Mapping[str, Sequence[Any]],
    *,
    unix_seconds: bool = False,
    complete_hours: bool = False,
) -> pd.DataFrame:
    if not times:
        return empty_frame()

    for column_values in values.values():
        if len(column_values) != len(times):
            raise ValueError("Each value list must match the timestamp list.")

    if unix_seconds:
        timestamps = pd.to_datetime(times, unit="s", utc=True, errors="coerce")
    else:
        timestamps = pd.to_datetime(times, utc=True, errors="coerce")

    frame = pd.DataFrame({TIME_COLUMN: timestamps.floor("h")})
    for column in (*TARGET_COLUMNS, *SUPPORT_COLUMNS):
        column_values = values.get(column, [None] * len(times))
        frame[column] = pd.to_numeric(column_values, errors="coerce")

    frame = (
        frame.dropna(subset=[TIME_COLUMN])
        .drop_duplicates(subset=[TIME_COLUMN], keep="last")
        .sort_values(TIME_COLUMN)
    )
    if frame.empty:
        return empty_frame()

    if complete_hours:
        hours = pd.date_range(
            start=frame[TIME_COLUMN].iloc[0],
            end=frame[TIME_COLUMN].iloc[-1],
            freq="h",
        )
        frame = (
            frame.set_index(TIME_COLUMN)
            .reindex(hours)
            .rename_axis(TIME_COLUMN)
            .reset_index()
        )

    return frame.loc[:, FRAME_COLUMNS].reset_index(drop=True)


def get_json(
    source: str,
    url: str,
    params: Mapping[str, Any],
) -> dict[str, Any] | None:
    for attempt in range(2):
        try:
            response = requests.get(url, params=params, timeout=(3, 10))
        except requests.RequestException as error:
            if attempt == 0:
                time.sleep(0.25)
                continue
            logger.warning("%s request failed (%s).", source, type(error).__name__)
            return None

        if response.status_code in RETRYABLE_STATUSES:
            if attempt == 0:
                time.sleep(0.25)
                continue
            logger.warning("%s returned HTTP %s.", source, response.status_code)
            return None

        if not response.ok:
            logger.warning("%s returned HTTP %s.", source, response.status_code)
            return None

        try:
            payload = response.json()
        except ValueError:
            logger.warning("%s returned invalid JSON.", source)
            return None

        if not isinstance(payload, dict):
            logger.warning("%s returned an unexpected JSON value.", source)
            return None
        return payload

    return None

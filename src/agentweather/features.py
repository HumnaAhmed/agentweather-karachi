import numpy as np
import pandas as pd

from agentweather.config import TARGET_COLUMNS
from agentweather.sources._common import TIME_COLUMN


ROLLING_WINDOWS = (3, 6, 24)


def build_features(frame: pd.DataFrame) -> pd.DataFrame:
    if TIME_COLUMN not in frame.columns:
        raise ValueError(f"Input frame must contain {TIME_COLUMN!r}.")
    missing_columns = [column for column in TARGET_COLUMNS if column not in frame]
    if missing_columns:
        raise ValueError(f"Input frame is missing targets: {', '.join(missing_columns)}.")

    result = frame.copy(deep=True)
    timestamps = pd.to_datetime(result[TIME_COLUMN], utc=True, errors="coerce")
    if timestamps.isna().any():
        raise ValueError("Input frame contains invalid timestamps.")
    if timestamps.duplicated().any() or not timestamps.is_monotonic_increasing:
        raise ValueError("Input timestamps must be unique and increasing.")
    if len(timestamps) > 1 and not timestamps.diff().iloc[1:].eq(
        pd.Timedelta(hours=1)
    ).all():
        raise ValueError("Input timestamps must be hourly and contiguous.")
    result[TIME_COLUMN] = timestamps

    hour = timestamps.dt.hour
    result["hour"] = hour
    result["day"] = timestamps.dt.day
    result["month"] = timestamps.dt.month
    result["day_of_week"] = timestamps.dt.day_of_week
    result["hour_sin"] = np.sin(2 * np.pi * hour / 24)
    result["hour_cos"] = np.cos(2 * np.pi * hour / 24)

    if "wind_dir" in result.columns:
        radians = np.deg2rad(pd.to_numeric(result["wind_dir"], errors="coerce"))
        if "wind_dir_sin" not in result.columns:
            result["wind_dir_sin"] = np.sin(radians)
        if "wind_dir_cos" not in result.columns:
            result["wind_dir_cos"] = np.cos(radians)

    for column in TARGET_COLUMNS:
        values = pd.to_numeric(result[column], errors="coerce")
        for periods in (1, 3):
            difference = values - values.shift(periods)
            if column == "wind_dir":
                difference = (difference + 180) % 360 - 180
            result[f"{column}_diff_{periods}h"] = difference

        for window in ROLLING_WINDOWS:
            rolling = values.rolling(window=window, min_periods=window)
            result[f"{column}_rolling_mean_{window}h"] = rolling.mean()
            result[f"{column}_rolling_std_{window}h"] = rolling.std()

        result[f"{column}_lag_24h"] = values.shift(24)
        result[f"target_{column}"] = values.shift(-24)

    result["is_forecast_row"] = np.arange(len(result)) >= max(len(result) - 24, 0)
    return result

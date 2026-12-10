import logging

import numpy as np
import pandas as pd

from agentweather.config import LATITUDE, LONGITUDE
from agentweather.sources._common import TIME_COLUMN


logger = logging.getLogger(__name__)
LINEAR_GAP_LIMITS = {
    "temperature_c": 3,
    "humidity_pct": 3,
    "wind_speed": 3,
    "aqi": 6,
    "pm2_5_ug_m3": 6,
    "pm10_ug_m3": 6,
    "precip_prob": 3,
}


def _short_gap_interpolation(
    values: pd.Series,
    max_gap: int,
) -> tuple[pd.Series, np.ndarray]:
    numeric = pd.Series(
        pd.to_numeric(values, errors="coerce").to_numpy(dtype=float),
        index=values.index,
        name=values.name,
    )
    missing = numeric.isna().to_numpy()
    interpolated = numeric.interpolate(method="linear", limit_area="inside")
    fill = np.zeros(len(numeric), dtype=bool)

    start = None
    for position, is_missing in enumerate(missing):
        if is_missing and start is None:
            start = position
        if start is not None and (not is_missing or position == len(missing) - 1):
            end = position if is_missing else position - 1
            gap_length = end - start + 1
            if gap_length <= max_gap:
                fill[start : end + 1] = interpolated.iloc[start : end + 1].notna()
            else:
                interpolated.iloc[start : end + 1] = np.nan
            start = None

    result = numeric.copy()
    result.iloc[fill] = interpolated.iloc[fill]
    return result, fill


def _night_hours(frame: pd.DataFrame) -> np.ndarray:
    timestamps = pd.to_datetime(frame[TIME_COLUMN], utc=True)
    day_of_year = timestamps.dt.day_of_year.to_numpy(dtype=float)
    hour = (
        timestamps.dt.hour.to_numpy(dtype=float)
        + timestamps.dt.minute.to_numpy(dtype=float) / 60
        + timestamps.dt.second.to_numpy(dtype=float) / 3600
    )
    days_in_year = np.where(timestamps.dt.is_leap_year.to_numpy(), 366.0, 365.0)
    gamma = 2 * np.pi / days_in_year * (day_of_year - 1 + (hour - 12) / 24)

    equation_of_time = 229.18 * (
        0.000075
        + 0.001868 * np.cos(gamma)
        - 0.032077 * np.sin(gamma)
        - 0.014615 * np.cos(2 * gamma)
        - 0.040849 * np.sin(2 * gamma)
    )
    declination = (
        0.006918
        - 0.399912 * np.cos(gamma)
        + 0.070257 * np.sin(gamma)
        - 0.006758 * np.cos(2 * gamma)
        + 0.000907 * np.sin(2 * gamma)
        - 0.002697 * np.cos(3 * gamma)
        + 0.00148 * np.sin(3 * gamma)
    )
    solar_minutes = (
        timestamps.dt.hour.to_numpy(dtype=float) * 60
        + timestamps.dt.minute.to_numpy(dtype=float)
        + timestamps.dt.second.to_numpy(dtype=float) / 60
        + equation_of_time
        + 4 * LONGITUDE
    ) % 1440
    hour_angle = np.deg2rad(solar_minutes / 4 - 180)
    latitude = np.deg2rad(LATITUDE)
    sine_elevation = (
        np.sin(latitude) * np.sin(declination)
        + np.cos(latitude) * np.cos(declination) * np.cos(hour_angle)
    )
    solar_elevation = np.rad2deg(np.arcsin(np.clip(sine_elevation, -1, 1)))
    return solar_elevation <= 0


def impute_missing(frame: pd.DataFrame) -> pd.DataFrame:
    if TIME_COLUMN not in frame.columns:
        raise ValueError(f"Input frame must contain {TIME_COLUMN!r}.")

    result = frame.copy(deep=True)
    original_columns = [
        column
        for column in result.columns
        if column != TIME_COLUMN and not column.endswith("_imputed")
    ]
    for column in original_columns:
        result[f"{column}_imputed"] = False

    for column, max_gap in LINEAR_GAP_LIMITS.items():
        if column not in result.columns:
            continue
        values, fill = _short_gap_interpolation(result[column], max_gap)
        result[column] = values
        result.loc[fill, f"{column}_imputed"] = True

    if "wind_dir" in result.columns:
        direction = pd.to_numeric(result["wind_dir"], errors="coerce")
        radians = np.deg2rad(direction.to_numpy(dtype=float))
        sine = pd.Series(np.sin(radians), index=result.index, name="wind_dir_sin")
        cosine = pd.Series(np.cos(radians), index=result.index, name="wind_dir_cos")
        sine_values, sine_fill = _short_gap_interpolation(sine, 3)
        cosine_values, cosine_fill = _short_gap_interpolation(cosine, 3)
        result["wind_dir_sin"] = sine_values
        result["wind_dir_cos"] = cosine_values
        result["wind_dir_sin_imputed"] = sine_fill
        result["wind_dir_cos_imputed"] = cosine_fill

        direction_missing = direction.isna().to_numpy()
        has_components = sine_values.notna().to_numpy() & cosine_values.notna().to_numpy()
        filled_direction = (
            np.rad2deg(np.arctan2(sine_values.to_numpy(), cosine_values.to_numpy()))
            % 360
        )
        filled_direction[np.isclose(filled_direction, 360)] = 0.0
        fill_direction = direction_missing & has_components
        direction_values = direction.copy()
        direction_values.iloc[fill_direction] = filled_direction[fill_direction]
        result["wind_dir"] = direction_values
        result.loc[fill_direction, "wind_dir_imputed"] = True

    if "precip_mm" in result.columns:
        precipitation = pd.to_numeric(result["precip_mm"], errors="coerce").copy()
        missing = precipitation.isna().to_numpy()
        fill = np.zeros(len(precipitation), dtype=bool)
        start = None
        for position, is_missing in enumerate(missing):
            if is_missing and start is None:
                start = position
            if start is not None and (
                not is_missing or position == len(missing) - 1
            ):
                end = position if is_missing else position - 1
                gap_length = end - start + 1
                bounded_by_zero = (
                    start > 0
                    and end < len(precipitation) - 1
                    and precipitation.iloc[start - 1] == 0
                    and precipitation.iloc[end + 1] == 0
                )
                if gap_length <= 3 and bounded_by_zero:
                    fill[start : end + 1] = True
                    precipitation.iloc[start : end + 1] = 0.0
                start = None
        result["precip_mm"] = precipitation
        result.loc[fill, "precip_mm_imputed"] = True

    if "uv_index" in result.columns:
        ultraviolet = pd.to_numeric(result["uv_index"], errors="coerce").copy()
        night = _night_hours(result)
        night_fill = ultraviolet.isna().to_numpy() & night
        ultraviolet.iloc[night_fill] = 0.0
        daytime, daytime_fill = _short_gap_interpolation(ultraviolet, 3)
        fill = night_fill | daytime_fill
        result["uv_index"] = daytime
        result.loc[fill, "uv_index_imputed"] = True

    value_columns = [
        column
        for column in result.columns
        if column != TIME_COLUMN and not column.endswith("_imputed")
    ]
    remaining_rows = int(result[value_columns].isna().any(axis=1).sum())
    logger.info("%d rows retain missing values after imputation.", remaining_rows)
    return result

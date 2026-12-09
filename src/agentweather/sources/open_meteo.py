import logging
from collections.abc import Mapping, Sequence
from typing import Any

import pandas as pd

from agentweather.config import LATITUDE, LONGITUDE, TARGET_COLUMNS
from agentweather.sources._common import (
    TIME_COLUMN,
    empty_frame,
    get_json,
    make_hourly_frame,
)


logger = logging.getLogger(__name__)
WEATHER_URL = "https://api.open-meteo.com/v1/forecast"
AIR_QUALITY_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
WEATHER_FIELDS = {
    "temperature_2m": "temperature_c",
    "precipitation": "precip_mm",
    "precipitation_probability": "precip_prob",
    "relative_humidity_2m": "humidity_pct",
    "wind_speed_10m": "wind_speed",
    "wind_direction_10m": "wind_dir",
}
AIR_QUALITY_FIELDS = {
    "us_aqi": "aqi",
    "uv_index": "uv_index",
}


def _hourly_frame(
    payload: Mapping[str, Any] | None,
    fields: Mapping[str, str],
    source: str,
) -> pd.DataFrame:
    if payload is None:
        return empty_frame()
    if payload.get("error") is True:
        logger.warning("%s returned an API error.", source)
        return empty_frame()

    hourly = payload.get("hourly")
    if not isinstance(hourly, dict) or not isinstance(hourly.get("time"), list):
        logger.warning("%s response did not contain hourly data.", source)
        return empty_frame()

    times = hourly["time"]
    values: dict[str, Sequence[Any]] = {}
    for api_field, column in fields.items():
        field_values = hourly.get(api_field)
        if not isinstance(field_values, list):
            field_values = [None] * len(times)
        values[column] = field_values

    try:
        return make_hourly_frame(times, values)
    except (TypeError, ValueError):
        logger.warning("%s hourly response had an unexpected shape.", source)
        return empty_frame()


def _combine_frames(
    weather: pd.DataFrame,
    air_quality: pd.DataFrame,
) -> pd.DataFrame:
    if weather.empty:
        return air_quality
    if air_quality.empty:
        return weather

    combined = (
        weather.set_index(TIME_COLUMN)
        .combine_first(air_quality.set_index(TIME_COLUMN))
        .reset_index()
    )
    return (
        combined.loc[:, [TIME_COLUMN, *TARGET_COLUMNS]]
        .sort_values(TIME_COLUMN)
        .reset_index(drop=True)
    )


def fetch_open_meteo() -> pd.DataFrame:
    shared_params = {
        "latitude": LATITUDE,
        "longitude": LONGITUDE,
        "forecast_hours": 24,
        "timezone": "UTC",
        "timeformat": "iso8601",
    }
    weather_params = {
        **shared_params,
        "hourly": ",".join(WEATHER_FIELDS),
        "temperature_unit": "celsius",
        "precipitation_unit": "mm",
        "wind_speed_unit": "ms",
    }
    air_quality_params = {
        **shared_params,
        "hourly": ",".join(AIR_QUALITY_FIELDS),
    }

    weather_payload = get_json("Open-Meteo weather", WEATHER_URL, weather_params)
    air_quality_payload = get_json(
        "Open-Meteo air quality",
        AIR_QUALITY_URL,
        air_quality_params,
    )
    weather = _hourly_frame(weather_payload, WEATHER_FIELDS, "Open-Meteo weather")
    air_quality = _hourly_frame(
        air_quality_payload,
        AIR_QUALITY_FIELDS,
        "Open-Meteo air quality",
    )
    return _combine_frames(weather, air_quality)

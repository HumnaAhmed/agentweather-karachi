import logging
from collections.abc import Iterator, Mapping, Sequence
from datetime import date, timedelta
from typing import Any

import pandas as pd

from agentweather.config import LATITUDE, LONGITUDE
from agentweather.sources._common import (
    FRAME_COLUMNS,
    TIME_COLUMN,
    empty_frame,
    get_json,
    make_hourly_frame,
)


logger = logging.getLogger(__name__)
WEATHER_URL = "https://api.open-meteo.com/v1/forecast"
AIR_QUALITY_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
HISTORICAL_WEATHER_URL = "https://historical-forecast-api.open-meteo.com/v1/forecast"
HISTORY_CHUNK_DAYS = 14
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
    "pm2_5": "pm2_5_ug_m3",
    "pm10": "pm10_ug_m3",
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
    if not isinstance(hourly, Mapping) or not isinstance(hourly.get("time"), list):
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
        combined.loc[:, FRAME_COLUMNS]
        .sort_values(TIME_COLUMN)
        .reset_index(drop=True)
    )


def _fetch_window(
    weather_url: str,
    params: Mapping[str, Any],
    weather_source: str,
    air_quality_source: str,
) -> pd.DataFrame:
    weather_params = {
        **params,
        "hourly": ",".join(WEATHER_FIELDS),
        "temperature_unit": "celsius",
        "precipitation_unit": "mm",
        "wind_speed_unit": "ms",
    }
    air_quality_params = {
        **params,
        "hourly": ",".join(AIR_QUALITY_FIELDS),
    }
    weather_payload = get_json(weather_source, weather_url, weather_params)
    air_quality_payload = get_json(
        air_quality_source,
        AIR_QUALITY_URL,
        air_quality_params,
    )
    weather = _hourly_frame(weather_payload, WEATHER_FIELDS, weather_source)
    air_quality = _hourly_frame(
        air_quality_payload,
        AIR_QUALITY_FIELDS,
        air_quality_source,
    )
    return _combine_frames(weather, air_quality)


def fetch_open_meteo() -> pd.DataFrame:
    return _fetch_window(
        WEATHER_URL,
        {
            "latitude": LATITUDE,
            "longitude": LONGITUDE,
            "forecast_hours": 24,
            "timezone": "UTC",
            "timeformat": "iso8601",
        },
        "Open-Meteo weather",
        "Open-Meteo air quality",
    )


def fetch_open_meteo_recent(past_days: int = 3) -> pd.DataFrame:
    return _fetch_window(
        WEATHER_URL,
        {
            "latitude": LATITUDE,
            "longitude": LONGITUDE,
            "past_days": past_days,
            "forecast_days": 1,
            "timezone": "UTC",
            "timeformat": "iso8601",
        },
        "Open-Meteo recent weather",
        "Open-Meteo recent air quality",
    )


def _history_chunks(start_date: date, end_date: date) -> Iterator[tuple[date, date]]:
    if start_date > end_date:
        raise ValueError("start_date must be on or before end_date.")

    chunk_start = start_date
    while chunk_start <= end_date:
        chunk_end = min(
            chunk_start + timedelta(days=HISTORY_CHUNK_DAYS - 1),
            end_date,
        )
        yield chunk_start, chunk_end
        chunk_start = chunk_end + timedelta(days=1)


def fetch_open_meteo_history(
    start_date: date,
    end_date: date,
) -> pd.DataFrame:
    frames = []
    for chunk_start, chunk_end in _history_chunks(start_date, end_date):
        frame = _fetch_window(
            HISTORICAL_WEATHER_URL,
            {
                "latitude": LATITUDE,
                "longitude": LONGITUDE,
                "start_date": chunk_start.isoformat(),
                "end_date": chunk_end.isoformat(),
                "timezone": "UTC",
                "timeformat": "iso8601",
            },
            "Open-Meteo historical weather",
            "Open-Meteo historical air quality",
        )
        if not frame.empty:
            frames.append(frame)

    if not frames:
        return empty_frame()

    combined = (
        pd.concat(frames, ignore_index=True)
        .groupby(TIME_COLUMN, as_index=False, sort=True)
        .first()
    )
    return combined.loc[:, FRAME_COLUMNS].reset_index(drop=True)

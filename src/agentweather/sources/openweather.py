import logging
from typing import Any

import pandas as pd

from agentweather.config import LATITUDE, LONGITUDE, get_secret
from agentweather.sources._common import empty_frame, get_json, make_hourly_frame


logger = logging.getLogger(__name__)
FORECAST_URL = "https://api.openweathermap.org/data/2.5/forecast"


def fetch_openweather(api_key: str | None = None) -> pd.DataFrame:
    if not api_key:
        try:
            api_key = get_secret("OPENWEATHER_API_KEY")
        except RuntimeError:
            logger.warning("OPENWEATHER_API_KEY is not set.")
            return empty_frame()

    payload = get_json(
        "OpenWeather",
        FORECAST_URL,
        {
            "lat": LATITUDE,
            "lon": LONGITUDE,
            "appid": api_key,
            "units": "metric",
            "cnt": 9,
        },
    )
    if payload is None:
        return empty_frame()
    if payload.get("cod") not in (None, 200, "200"):
        logger.warning("OpenWeather returned an API error.")
        return empty_frame()

    records = payload.get("list")
    if not isinstance(records, list):
        logger.warning("OpenWeather response did not contain forecast records.")
        return empty_frame()

    try:
        rows = [record for record in records if isinstance(record, dict)]
        times = [record.get("dt") for record in rows]
        temperatures: list[Any] = []
        humidities: list[Any] = []
        wind_speeds: list[Any] = []
        wind_directions: list[Any] = []

        for record in rows:
            main = record.get("main")
            wind = record.get("wind")
            main = main if isinstance(main, dict) else {}
            wind = wind if isinstance(wind, dict) else {}
            temperatures.append(main.get("temp"))
            humidities.append(main.get("humidity"))
            wind_speeds.append(wind.get("speed"))
            wind_directions.append(wind.get("deg"))
    except (AttributeError, TypeError, ValueError):
        logger.warning("OpenWeather forecast response had an unexpected shape.")
        return empty_frame()

    return make_hourly_frame(
        times,
        {
            "temperature_c": temperatures,
            "humidity_pct": humidities,
            "wind_speed": wind_speeds,
            "wind_dir": wind_directions,
        },
        unix_seconds=True,
        complete_hours=True,
    )

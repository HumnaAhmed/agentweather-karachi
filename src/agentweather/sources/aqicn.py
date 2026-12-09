import logging
from typing import Any

import pandas as pd

from agentweather.config import LATITUDE, LONGITUDE, get_secret
from agentweather.sources._common import empty_frame, get_json, make_hourly_frame


logger = logging.getLogger(__name__)
FEED_URL = "https://api.waqi.info/feed/geo:{latitude};{longitude}/"


def fetch_aqicn(api_token: str | None = None) -> pd.DataFrame:
    if not api_token:
        try:
            api_token = get_secret("AQICN_API_TOKEN")
        except RuntimeError:
            logger.warning("AQICN_API_TOKEN is not set.")
            return empty_frame()

    url = FEED_URL.format(latitude=LATITUDE, longitude=LONGITUDE)
    payload = get_json("AQICN", url, {"token": api_token})
    if payload is None:
        return empty_frame()
    if payload.get("status") != "ok":
        logger.warning("AQICN returned a non-ok status.")
        return empty_frame()

    data = payload.get("data")
    if not isinstance(data, dict):
        logger.warning("AQICN response did not contain feed data.")
        return empty_frame()

    time_data = data.get("time")
    if not isinstance(time_data, dict) or time_data.get("v") is None:
        logger.warning("AQICN response did not contain a UTC timestamp.")
        return empty_frame()

    try:
        aqi: list[Any] = [data.get("aqi")]
        times = [time_data["v"]]
        return make_hourly_frame(
            times,
            {"aqi": aqi},
            unix_seconds=True,
        )
    except (KeyError, TypeError, ValueError):
        logger.warning("AQICN response had an unexpected shape.")
        return empty_frame()

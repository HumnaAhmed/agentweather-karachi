import json
from pathlib import Path

import pandas as pd

from agentweather.config import TARGET_COLUMNS
from agentweather.sources import open_meteo


FIXTURES = Path(__file__).parent / "fixtures"


def read_fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_open_meteo_combines_weather_and_air_quality(monkeypatch):
    weather = read_fixture("open_meteo_weather.json")
    air_quality = read_fixture("open_meteo_air_quality.json")
    requests = []

    def fake_get_json(source, url, params):
        requests.append((url, params))
        if url == open_meteo.WEATHER_URL:
            return weather
        return air_quality

    monkeypatch.setattr(open_meteo, "get_json", fake_get_json)

    frame = open_meteo.fetch_open_meteo()

    assert list(frame.columns) == ["timestamp_utc", *TARGET_COLUMNS]
    assert len(frame) == 2
    assert str(frame["timestamp_utc"].dt.tz) == "UTC"
    assert frame.loc[0, "temperature_c"] == 27.2
    assert frame.loc[0, "precip_mm"] == 0.1
    assert frame.loc[0, "precip_prob"] == 20
    assert frame.loc[0, "humidity_pct"] == 60
    assert frame.loc[0, "uv_index"] == 1.1
    assert frame.loc[0, "aqi"] == 72
    assert frame.loc[0, "wind_speed"] == 2.4
    assert frame.loc[0, "wind_dir"] == 270
    assert requests[0][1]["wind_speed_unit"] == "ms"
    assert requests[0][1]["timezone"] == "UTC"
    assert requests[1][1]["hourly"] == "us_aqi,uv_index"


def test_open_meteo_keeps_weather_when_air_quality_fails(monkeypatch):
    weather = read_fixture("open_meteo_weather.json")

    def fake_get_json(source, url, params):
        return weather if url == open_meteo.WEATHER_URL else None

    monkeypatch.setattr(open_meteo, "get_json", fake_get_json)

    frame = open_meteo.fetch_open_meteo()

    assert len(frame) == 2
    assert frame.loc[0, "temperature_c"] == 27.2
    assert pd.isna(frame.loc[0, "aqi"])
    assert pd.isna(frame.loc[0, "uv_index"])


def test_open_meteo_returns_empty_frame_when_both_requests_fail(monkeypatch):
    monkeypatch.setattr(open_meteo, "get_json", lambda *args, **kwargs: None)

    frame = open_meteo.fetch_open_meteo()

    assert frame.empty
    assert list(frame.columns) == ["timestamp_utc", *TARGET_COLUMNS]

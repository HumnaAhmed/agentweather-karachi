import json
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from agentweather.sources import open_meteo
from agentweather.sources._common import FRAME_COLUMNS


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

    assert list(frame.columns) == list(FRAME_COLUMNS)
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
    assert frame.loc[0, "pm2_5_ug_m3"] == 14.2
    assert frame.loc[0, "pm10_ug_m3"] == 18.4
    assert requests[0][1]["wind_speed_unit"] == "ms"
    assert requests[0][1]["timezone"] == "UTC"
    assert requests[1][1]["hourly"] == "us_aqi,uv_index,pm2_5,pm10"


def test_open_meteo_recent_requests_three_past_days(monkeypatch):
    weather = read_fixture("open_meteo_weather.json")
    air_quality = read_fixture("open_meteo_air_quality.json")
    requests = []

    def fake_get_json(source, url, params):
        requests.append(params)
        return weather if url == open_meteo.WEATHER_URL else air_quality

    monkeypatch.setattr(open_meteo, "get_json", fake_get_json)

    frame = open_meteo.fetch_open_meteo_recent()

    assert len(frame) == 2
    assert all(params["past_days"] == 3 for params in requests)
    assert all(params["forecast_days"] == 1 for params in requests)
    assert all(params["timezone"] == "UTC" for params in requests)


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


def test_open_meteo_keeps_weather_when_air_quality_returns_api_error(monkeypatch):
    weather = read_fixture("open_meteo_weather.json")

    def fake_get_json(source, url, params):
        if url == open_meteo.AIR_QUALITY_URL:
            return {"error": True, "reason": "sample error"}
        return weather

    monkeypatch.setattr(open_meteo, "get_json", fake_get_json)

    frame = open_meteo.fetch_open_meteo()

    assert len(frame) == 2
    assert frame["temperature_c"].notna().all()
    assert frame["aqi"].isna().all()
    assert frame["uv_index"].isna().all()


def test_open_meteo_returns_empty_frame_when_both_requests_fail(monkeypatch):
    monkeypatch.setattr(open_meteo, "get_json", lambda *args, **kwargs: None)

    frame = open_meteo.fetch_open_meteo()

    assert frame.empty
    assert list(frame.columns) == list(FRAME_COLUMNS)


def test_open_meteo_history_chunks_ranges_and_merges_fixture_responses(
    monkeypatch,
):
    weather = read_fixture("open_meteo_weather.json")
    air_quality = read_fixture("open_meteo_air_quality.json")
    requests = []

    def fake_get_json(source, url, params):
        requests.append((url, params))
        payload = weather if url == open_meteo.HISTORICAL_WEATHER_URL else air_quality
        start = params["start_date"]
        payload = json.loads(json.dumps(payload))
        payload["hourly"]["time"] = [f"{start}T00:00", f"{start}T01:00"]
        return payload

    monkeypatch.setattr(open_meteo, "get_json", fake_get_json)

    frame = open_meteo.fetch_open_meteo_history(
        date(2025, 12, 8),
        date(2025, 12, 22),
    )

    ranges = [
        (params["start_date"], params["end_date"])
        for _, params in requests
    ]
    assert ranges == [
        ("2025-12-08", "2025-12-21"),
        ("2025-12-08", "2025-12-21"),
        ("2025-12-22", "2025-12-22"),
        ("2025-12-22", "2025-12-22"),
    ]
    assert [url for url, _ in requests] == [
        open_meteo.HISTORICAL_WEATHER_URL,
        open_meteo.AIR_QUALITY_URL,
        open_meteo.HISTORICAL_WEATHER_URL,
        open_meteo.AIR_QUALITY_URL,
    ]
    assert len(frame) == 4
    assert list(frame.columns) == list(FRAME_COLUMNS)
    assert str(frame["timestamp_utc"].dt.tz) == "UTC"
    assert frame["timestamp_utc"].is_monotonic_increasing
    assert frame["aqi"].notna().all()
    assert frame["temperature_c"].notna().all()


def test_open_meteo_history_rejects_reversed_date_range():
    with pytest.raises(ValueError, match="start_date must be"):
        open_meteo.fetch_open_meteo_history(
            date(2025, 12, 9),
            date(2025, 12, 8),
        )


def test_open_meteo_history_returns_weather_when_air_quality_fails(monkeypatch):
    weather = read_fixture("open_meteo_weather.json")
    monkeypatch.setattr(
        open_meteo,
        "get_json",
        lambda source, url, params: (
            weather if url == open_meteo.HISTORICAL_WEATHER_URL else None
        ),
    )

    frame = open_meteo.fetch_open_meteo_history(
        date(2025, 12, 8),
        date(2025, 12, 8),
    )

    assert len(frame) == 2
    assert frame["temperature_c"].notna().all()
    assert frame["aqi"].isna().all()

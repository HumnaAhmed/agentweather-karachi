import json
from pathlib import Path

import pandas as pd

from agentweather.config import TARGET_COLUMNS
from agentweather.sources import openweather


FIXTURE = Path(__file__).parent / "fixtures" / "openweather_forecast.json"


def test_openweather_returns_standard_hourly_frame(monkeypatch):
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    monkeypatch.setattr(openweather, "get_json", lambda *args, **kwargs: payload)

    frame = openweather.fetch_openweather(api_key="test-key")

    assert list(frame.columns) == ["timestamp_utc", *TARGET_COLUMNS]
    assert len(frame) == 4
    assert str(frame["timestamp_utc"].dt.tz) == "UTC"
    assert frame.loc[0, "temperature_c"] == 28.5
    assert pd.isna(frame.loc[1, "temperature_c"])
    assert frame.loc[0, "wind_speed"] == 3.2
    assert frame.loc[0, "wind_dir"] == 275
    assert frame["aqi"].isna().all()
    assert frame["precip_mm"].isna().all()
    assert frame["precip_prob"].isna().all()
    assert frame["uv_index"].isna().all()


def test_openweather_returns_empty_frame_after_request_failure(monkeypatch):
    monkeypatch.setattr(openweather, "get_json", lambda *args, **kwargs: None)

    frame = openweather.fetch_openweather(api_key="test-key")

    assert frame.empty
    assert list(frame.columns) == ["timestamp_utc", *TARGET_COLUMNS]


def test_openweather_skips_when_key_is_missing(monkeypatch, caplog):
    monkeypatch.delenv("OPENWEATHER_API_KEY", raising=False)

    frame = openweather.fetch_openweather()

    assert frame.empty
    assert "OPENWEATHER_API_KEY is not set" in caplog.text

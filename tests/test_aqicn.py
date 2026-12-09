import json
from pathlib import Path

import pandas as pd

from agentweather.config import TARGET_COLUMNS
from agentweather.sources import aqicn


FIXTURE = Path(__file__).parent / "fixtures" / "aqicn_feed.json"


def test_aqicn_returns_current_aqi_only(monkeypatch):
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    monkeypatch.setattr(aqicn, "get_json", lambda *args, **kwargs: payload)

    frame = aqicn.fetch_aqicn(api_token="test-token")

    assert list(frame.columns) == ["timestamp_utc", *TARGET_COLUMNS]
    assert len(frame) == 1
    assert frame.loc[0, "aqi"] == 86
    assert str(frame["timestamp_utc"].dt.tz) == "UTC"
    assert frame.loc[0, "timestamp_utc"].minute == 0
    assert frame.drop(columns=["timestamp_utc", "aqi"]).isna().all().all()


def test_aqicn_returns_empty_frame_after_api_error(monkeypatch):
    monkeypatch.setattr(
        aqicn,
        "get_json",
        lambda *args, **kwargs: {"status": "error", "data": "invalid token"},
    )

    frame = aqicn.fetch_aqicn(api_token="test-token")

    assert frame.empty
    assert list(frame.columns) == ["timestamp_utc", *TARGET_COLUMNS]


def test_aqicn_skips_when_token_is_missing(monkeypatch, caplog):
    monkeypatch.delenv("AQICN_API_TOKEN", raising=False)

    frame = aqicn.fetch_aqicn()

    assert frame.empty
    assert "AQICN_API_TOKEN is not set" in caplog.text

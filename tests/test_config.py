import pytest

from agentweather.config import (
    CITY_NAME,
    LATITUDE,
    LONGITUDE,
    TARGET_COLUMNS,
    TIMEZONE,
    get_secret,
)


def test_karachi_configuration():
    assert (CITY_NAME, LATITUDE, LONGITUDE, TIMEZONE) == (
        "Karachi",
        24.8607,
        67.0011,
        "Asia/Karachi",
    )
    assert TARGET_COLUMNS == (
        "aqi",
        "temperature_c",
        "precip_mm",
        "precip_prob",
        "humidity_pct",
        "uv_index",
        "wind_speed",
        "wind_dir",
    )


def test_get_secret_reads_environment_variable(monkeypatch):
    monkeypatch.setenv("OPENWEATHER_API_KEY", "test-value")

    assert get_secret("OPENWEATHER_API_KEY") == "test-value"


def test_get_secret_fails_when_missing(monkeypatch):
    monkeypatch.delenv("AQICN_API_TOKEN", raising=False)

    with pytest.raises(RuntimeError, match="AQICN_API_TOKEN"):
        get_secret("AQICN_API_TOKEN")

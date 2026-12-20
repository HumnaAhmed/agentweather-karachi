import numpy as np
import pandas as pd
import pytest

from agentweather import training
from agentweather.config import TARGET_COLUMNS
from agentweather.features import build_features
from agentweather.forecast import Champion, forecast_next_24h


HOURS = 24 * 20


def raw_frame():
    times = pd.date_range("2026-01-01", periods=HOURS, freq="h", tz="UTC")
    wave = np.sin(2 * np.pi * np.arange(HOURS) / 24)
    noise = np.random.default_rng(0).normal(0, 0.3, HOURS)
    frame = pd.DataFrame({"timestamp_utc": times})
    for column in TARGET_COLUMNS:
        frame[column] = 20 + 5 * wave + noise
    frame["precip_mm"] = np.where(noise > 0.3, noise, 0.0)
    frame["pm2_5_ug_m3"] = frame["pm10_ug_m3"] = 30 + noise
    return frame


@pytest.fixture(scope="module", name="fitted")
def fixture_fitted():
    frame = build_features(raw_frame())
    train, validation = training.production_split(frame, days=5)
    shared = {"frame": frame}
    return {
        family: training._fit(family, column, train, validation, shared)
        for family, column in (
            ("baseline", "aqi"),
            ("ridge", "temperature_c"),
            ("random_forest", "humidity_pct"),
            ("sarimax", "wind_speed"),
            ("lstm", "wind_dir"),
            ("hurdle_rf", "precip_mm"),
        )
    }


def champions_from(fitted):
    champions = {
        predictor.column: Champion(predictor, f"karachi_{predictor.column}", 1)
        for predictor in fitted.values()
    }
    for column in TARGET_COLUMNS:
        champions.setdefault(
            column, Champion(training.BaselinePredictor(column), f"karachi_{column}", 1)
        )
    return champions


def test_every_metric_gets_24_consecutive_hours(fitted):
    frame = build_features(raw_frame())

    forecast = forecast_next_24h(champions_from(fitted), frame)

    assert len(forecast) == 24 * 8
    for _, part in forecast.groupby("metric"):
        assert len(part) == 24
        assert part["target_time_utc"].diff().iloc[1:].eq(pd.Timedelta(hours=1)).all()
        assert part["target_time_utc"].iloc[-1] == frame["timestamp_utc"].iloc[-1] + pd.Timedelta(hours=24)
        assert (part["target_time_utc"] - part["origin_time_utc"]).eq(pd.Timedelta(hours=24)).all()
    assert forecast.loc[forecast["metric"] == "wind_dir", "value"].between(0, 360).all()


def test_data_after_an_origin_does_not_change_its_forecast(fitted):
    raw = raw_frame()
    changed = raw.copy()
    origin = HOURS - 12
    changed.loc[origin + 1 :, [*TARGET_COLUMNS, "pm2_5_ug_m3", "pm10_ug_m3"]] = 99.0

    champions = champions_from(fitted)
    before = forecast_next_24h(champions, build_features(raw))
    after = forecast_next_24h(champions, build_features(changed))

    unchanged = before["origin_time_utc"] <= raw["timestamp_utc"].iloc[origin]
    assert unchanged.sum() == 13 * 8
    np.testing.assert_allclose(before.loc[unchanged, "value"], after.loc[unchanged, "value"], rtol=1e-6)
    assert not np.allclose(before.loc[~unchanged, "value"], after.loc[~unchanged, "value"])


def test_a_baseline_champion_repeats_the_origin_hour(fitted):
    frame = build_features(raw_frame())

    forecast = forecast_next_24h(champions_from(fitted), frame)

    values = forecast.loc[forecast["metric"] == "aqi", "value"]
    np.testing.assert_array_equal(values, frame["aqi"].iloc[-24:].clip(0, 500))

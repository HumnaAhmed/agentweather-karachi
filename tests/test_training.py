import numpy as np
import pandas as pd
import pytest

from agentweather import training
from agentweather.config import TARGET_COLUMNS
from agentweather.features import build_features
from agentweather.predictors import BaselinePredictor


def make_frame(hours=24 * 50):
    times = pd.date_range("2026-01-01", periods=hours, freq="h", tz="UTC")
    wave = np.sin(2 * np.pi * np.arange(hours) / 24)
    noise = np.random.default_rng(0).normal(0, 0.1, hours)
    frame = pd.DataFrame({"timestamp_utc": times})
    for column in TARGET_COLUMNS:
        frame[column] = 20 + 5 * wave + noise
    frame["pm2_5_ug_m3"] = frame["pm10_ug_m3"] = 30 + noise
    return build_features(frame)


def test_split_has_a_24_hour_gap_and_no_overlap():
    frame = make_frame()

    train, validation = training.production_split(frame, days=10)

    assert len(validation) == 240
    assert not set(train["timestamp_utc"]) & set(validation["timestamp_utc"])
    gap = validation["timestamp_utc"].iloc[0] - train["timestamp_utc"].iloc[-1]
    assert gap == pd.Timedelta(hours=25)
    # No training target is taken from a validation hour.
    assert train["timestamp_utc"].iloc[-1] + pd.Timedelta(hours=24) < validation["timestamp_utc"].iloc[0]


def test_validation_ends_at_the_newest_row_with_a_target():
    frame = make_frame()

    _, validation = training.production_split(frame, days=10)

    assert validation["timestamp_utc"].iloc[-1] == frame["timestamp_utc"].iloc[-25]


def test_validation_rows_never_reach_a_fit(monkeypatch):
    frame = make_frame()
    seen = {}

    def fake_lstm(train, validation=None, **options):
        seen["lstm"] = (train, validation)
        raise StopIteration

    monkeypatch.setattr(training, "fit_lstm", fake_lstm)
    with pytest.raises(StopIteration):
        training.train_candidates(frame, families=("baseline", "lstm"))

    train, validation = seen["lstm"]
    assert validation is None
    assert train["timestamp_utc"].max() < training.production_split(frame)[1]["timestamp_utc"].min()


def test_candidates_are_scored_on_the_same_rows():
    run = training.train_candidates(make_frame(), families=("baseline", "ridge"))

    assert set(run.results["family"]) == {"baseline", "ridge"}
    assert len(run.results) == 16
    assert len(run.windows["aqi"].scored) == 30 * 24
    assert run.results.groupby("target")["champion"].sum().eq(1).all()
    assert isinstance(run.predictors["aqi", "baseline"], BaselinePredictor)


def metrics(**rmse):
    return {family: {"rmse": value} for family, value in rmse.items()}


def test_champion_is_the_lowest_eligible_rmse():
    assert training.choose_champion(metrics(baseline=2.0, ridge=1.5, lstm=1.0, sarimax=3.0)) == "lstm"


def test_baseline_stays_when_nothing_beats_it():
    assert training.choose_champion(metrics(baseline=1.0, ridge=1.0, lstm=1.2)) == "baseline"


def test_tie_goes_to_the_earlier_family():
    assert training.choose_champion(metrics(baseline=2.0, lstm=1.0, ridge=1.0)) == "ridge"


def test_a_constant_zero_target_keeps_the_baseline():
    assert training.choose_champion(metrics(baseline=0.0, ridge=0.0, hurdle_rf=0.0)) == "baseline"


def test_a_gap_in_the_hours_is_refused():
    frame = make_frame().drop(index=100)

    with pytest.raises(ValueError, match="gaps"):
        training.ordered_hourly(frame)


def rainy_frame(wet_hours, days=260):
    """Dry except for the given hours, counted back from the newest target."""
    frame = make_frame(24 * days)
    frame["target_precip_mm"] = np.where(frame["is_forecast_row"], np.nan, 0.0)
    newest = len(frame) - 25
    frame.loc[[newest - hour for hour in wet_hours], "target_precip_mm"] = 1.0
    return frame


def test_a_wet_month_keeps_the_30_day_window():
    frame = rainy_frame(range(0, 600, 10))

    assert training.validation_days(frame, "precip_mm") == (30, True)


def test_a_dry_month_stretches_the_rain_window_only():
    # 50 wet hours that start 70 days before the newest row.
    frame = rainy_frame(range(24 * 70, 24 * 70 + 50))

    days, enough = training.validation_days(frame, "precip_prob")
    window = training.make_window(frame, "precip_prob")

    assert (days, enough) == (73, True)
    assert window.wet_rows >= 50
    assert len(window.validation) == 24 * 73
    assert window.train["timestamp_utc"].max() + pd.Timedelta(hours=24) < window.validation["timestamp_utc"].min()
    assert training.validation_days(frame, "aqi") == (30, True)


def test_not_enough_rain_in_180_days():
    frame = rainy_frame(range(0, 20))

    assert training.validation_days(frame, "precip_mm") == (180, False)
    window = training.make_window(frame, "precip_mm")
    assert (window.days, window.wet_rows, window.enough_wet) == (180, 20, False)

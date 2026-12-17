import numpy as np
import pandas as pd
import pytest

from agentweather.sarimax import (
    CANDIDATES,
    FittedSarimax,
    _model,
    at_origin_hours,
    fit_candidate,
    fit_sarimax,
    fourier_terms,
)


def seasonal_series(hours=600, seed=0):
    index = pd.date_range("2025-01-01", periods=hours, freq="h", tz="UTC")
    noise = np.random.default_rng(seed).normal(0, 0.2, hours)
    return pd.Series(20 + 5 * np.sin(2 * np.pi * index.hour / 24) + noise, index=index)


@pytest.fixture(scope="module")
def fitted():
    return fit_candidate(seasonal_series().iloc[:400], "temperature_c", CANDIDATES[0])


def test_forecasts_have_one_value_per_origin(fitted):
    series = seasonal_series()

    result = fitted.predict(series)

    assert result.index.equals(series.index)
    assert result.notna().all()


def test_data_after_the_origin_does_not_change_the_forecast(fitted):
    series = seasonal_series()
    changed = series.copy()
    changed.iloc[501:] = 1000.0

    before, after = fitted.predict(series), fitted.predict(changed)

    np.testing.assert_array_equal(before.iloc[:501], after.iloc[:501])
    assert not np.allclose(before.iloc[501:], after.iloc[501:])


@pytest.mark.parametrize("spec", CANDIDATES)
def test_forecast_matches_applying_the_parameters_to_data_up_to_the_origin(spec):
    series = seasonal_series()
    model = fit_candidate(series.iloc[:400], "temperature_c", spec)
    full = _model(series, spec).filter(model.params[0])

    for origin in (450, 520):
        known = series.iloc[: origin + 1]
        applied = full.apply(known.to_numpy(), exog=fourier_terms(known.index))
        future = fourier_terms(series.index[origin + 1 : origin + 25])
        expected = applied.forecast(24, exog=future)[-1]
        assert model.predict(series).iloc[origin] == pytest.approx(expected, abs=1e-6)


def test_forecasts_are_clipped_to_valid_ranges():
    model = fit_candidate(seasonal_series().iloc[:400] * 20, "humidity_pct", CANDIDATES[0])

    result = model.predict(seasonal_series() * 20).dropna()

    assert result.between(0, 100).all()
    assert (result == 100).any()


def test_wind_direction_comes_back_in_degrees():
    angles = seasonal_series() * 0 + 350.0
    model = FittedSarimax("wind_dir", CANDIDATES[0], [None, None], True)
    model.params = fit_candidate(angles.iloc[:400] + seasonal_series().iloc[:400], "wind_dir", CANDIDATES[0]).params

    result = model.predict(angles + seasonal_series()).dropna()

    assert ((result >= 0) & (result < 360)).all()


def test_selection_learns_the_daily_cycle():
    series = seasonal_series()
    frame = pd.DataFrame(
        {"timestamp_utc": series.index[400:550], "target_temperature_c": series.iloc[424:574].to_numpy()}
    )

    model, trials = fit_sarimax(
        series.iloc[:400], series.iloc[:550], at_origin_hours(frame), "temperature_c"
    )

    assert len(trials) == len(CANDIDATES)
    assert min(error for _, error, _ in trials) < 0.5
    assert model.spec in CANDIDATES

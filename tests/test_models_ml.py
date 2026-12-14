import numpy as np
import pandas as pd
import pytest

from agentweather import metrics
from agentweather.models_ml import clip_predictions, fit_model, input_columns
from agentweather.splits import TARGET_NAMES


def make_frame(rows=80):
    angle = np.linspace(0, 4 * np.pi, rows)
    frame = pd.DataFrame(
        {
            "timestamp_utc": pd.date_range("2025-01-01", periods=rows, freq="h", tz="UTC"),
            "ts_epoch": np.arange(rows),
            "city": "Karachi",
            "is_forecast_row": False,
            "wave_sin": np.sin(angle),
            "wave_cos": np.cos(angle),
        }
    )
    for name in TARGET_NAMES:
        frame[name] = np.arange(rows, dtype=float)
    frame["target_wind_dir"] = np.rad2deg(angle) % 360
    return frame


def test_inputs_leave_out_identifiers_flags_and_targets():
    assert input_columns(make_frame()) == ["wave_sin", "wave_cos"]


@pytest.mark.parametrize(
    "column, expected",
    [
        ("aqi", [0, 50, 500]),
        ("humidity_pct", [0, 50, 100]),
        ("precip_prob", [0, 50, 100]),
        ("precip_mm", [0, 50, 900]),
        ("uv_index", [0, 50, 900]),
        ("wind_speed", [0, 50, 900]),
        ("temperature_c", [-5, 50, 900]),
    ],
)
def test_predictions_are_clipped_to_valid_ranges(column, expected):
    result = clip_predictions(np.array([-5.0, 50.0, 900.0]), column)

    np.testing.assert_allclose(result, expected)


def test_wind_regressors_round_trip_to_the_angle():
    frame = make_frame()

    model = fit_model(frame, frame, "wind_dir", "ridge", settings=[{"alpha": 1e-8}])

    assert len(model.estimators) == 2
    errors = metrics.circular_difference(frame["target_wind_dir"].to_numpy(), model.predict(frame))
    assert np.abs(errors).max() < 0.01


@pytest.mark.parametrize("family", ["ridge", "random_forest"])
def test_training_returns_one_prediction_per_row(family):
    frame = make_frame()
    frame.loc[0, "wave_sin"] = np.nan

    model = fit_model(frame, frame.iloc[40:], "aqi", family, n_estimators=5)
    predictions = model.predict(frame.iloc[50:])

    assert len(predictions) == 30
    assert np.isfinite(predictions).all()

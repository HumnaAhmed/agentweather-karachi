import numpy as np
import pandas as pd
import pytest

from agentweather import metrics
from agentweather.baseline import naive_prediction


def test_rmse_mae_r2_on_a_small_example():
    actual, predicted = [1, 2, 3], [1, 2, 4]

    assert metrics.rmse(actual, predicted) == pytest.approx(np.sqrt(1 / 3))
    assert metrics.mae(actual, predicted) == pytest.approx(1 / 3)
    assert metrics.r2(actual, predicted) == pytest.approx(0.5)


def test_wind_error_wraps_around_north():
    assert metrics.mae([359.0], [1.0], circular=True) == pytest.approx(2)
    assert metrics.rmse([1.0], [359.0], circular=True) == pytest.approx(2)


def test_components_convert_back_to_degrees():
    angles = np.array([0.0, 1.0, 90.0, 180.0, 270.0, 359.0])
    radians = np.deg2rad(angles)

    result = metrics.degrees_from_components(np.sin(radians), np.cos(radians))

    np.testing.assert_allclose(metrics.circular_difference(angles, result), 0, atol=1e-9)
    assert ((result >= 0) & (result < 360)).all()


def test_wind_score_reports_sin_and_cos_r2():
    result = metrics.score([10.0, 100.0, 200.0], [10.0, 100.0, 200.0], "wind_dir")

    assert result["r2_sin"] == pytest.approx(1)
    assert result["r2_cos"] == pytest.approx(1)


def test_naive_prediction_is_the_value_24_hours_before_the_target():
    frame = pd.DataFrame({"aqi": [50.0], "aqi_lag_24h": [10.0]})

    assert naive_prediction(frame, "aqi").tolist() == [50.0]

import numpy as np
import pytest

from agentweather.baseline import circular_difference, regression_metrics


def test_regression_metrics_match_expected_linear_values():
    metrics = regression_metrics([1, 2, 3], [1, 2, 4])

    assert metrics["rmse"] == pytest.approx(np.sqrt(1 / 3))
    assert metrics["mae"] == pytest.approx(1 / 3)
    assert metrics["r2"] == pytest.approx(0.5)


def test_wind_direction_uses_shortest_circular_difference():
    differences = circular_difference(
        np.array([359.0, 1.0]),
        np.array([1.0, 359.0]),
    )
    metrics = regression_metrics(
        [359.0, 1.0],
        [1.0, 359.0],
        circular=True,
    )

    np.testing.assert_allclose(differences, [-2.0, 2.0])
    assert metrics["rmse"] == pytest.approx(2)
    assert metrics["mae"] == pytest.approx(2)
    assert metrics["r2"] == pytest.approx(-3)


def test_regression_metrics_reject_empty_or_mismatched_values():
    with pytest.raises(ValueError, match="matching shapes"):
        regression_metrics([1, 2], [1])
    with pytest.raises(ValueError, match="at least one"):
        regression_metrics([np.nan], [1])

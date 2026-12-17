import numpy as np
import pytest

from agentweather.hurdle import best_threshold, combine


def test_amount_is_used_only_above_the_threshold():
    result = combine(np.array([0.2, 0.5, 0.9]), np.array([1.0, 2.0, 3.0]), 0.5)

    np.testing.assert_array_equal(result, [0.0, 0.0, 3.0])


def test_threshold_with_the_lowest_mae_is_chosen():
    probability = np.array([0.1, 0.4, 0.8])
    amount = np.array([1.0, 1.0, 1.0])
    actual = np.array([0.0, 1.0, 1.0])

    threshold, error = best_threshold(probability, amount, actual, thresholds=np.array([0.0, 0.2, 0.5]))

    assert threshold == pytest.approx(0.2)
    assert error == pytest.approx(0)

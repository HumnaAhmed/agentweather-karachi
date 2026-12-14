import numpy as np
import pandas as pd

from agentweather import metrics
from agentweather.metrics import circular_difference


def naive_prediction(frame: pd.DataFrame, column: str) -> pd.Series:
    """Forecast target_<column> with the value known 24 hours before it.

    The target of a row is the value at t + 24h, so that value is the one in the
    row itself. The <column>_lag_24h feature is 48 hours older than the target.
    """
    return frame[column]


def regression_metrics(
    actual: pd.Series | np.ndarray,
    predicted: pd.Series | np.ndarray,
    *,
    circular: bool = False,
) -> dict[str, float]:
    return {
        "rmse": metrics.rmse(actual, predicted, circular=circular),
        "mae": metrics.mae(actual, predicted, circular=circular),
        "r2": metrics.r2(actual, predicted, circular=circular),
    }

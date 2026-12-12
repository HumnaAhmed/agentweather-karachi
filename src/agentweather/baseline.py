import numpy as np
import pandas as pd


def circular_difference(actual: np.ndarray, predicted: np.ndarray) -> np.ndarray:
    return (actual - predicted + 180) % 360 - 180


def regression_metrics(
    actual: pd.Series | np.ndarray,
    predicted: pd.Series | np.ndarray,
    *,
    circular: bool = False,
) -> dict[str, float]:
    actual_values = pd.to_numeric(pd.Series(actual), errors="coerce").to_numpy(
        dtype=float
    )
    predicted_values = pd.to_numeric(
        pd.Series(predicted), errors="coerce"
    ).to_numpy(dtype=float)
    if actual_values.shape != predicted_values.shape:
        raise ValueError("Actual and predicted values must have matching shapes.")

    valid = np.isfinite(actual_values) & np.isfinite(predicted_values)
    actual_values = actual_values[valid]
    predicted_values = predicted_values[valid]
    if not len(actual_values):
        raise ValueError("Metrics require at least one valid observation.")

    if circular:
        errors = circular_difference(actual_values, predicted_values)
        radians = np.deg2rad(actual_values)
        mean_direction = np.rad2deg(
            np.arctan2(np.sin(radians).mean(), np.cos(radians).mean())
        ) % 360
        baseline_errors = circular_difference(
            actual_values,
            np.full(len(actual_values), mean_direction),
        )
    else:
        errors = actual_values - predicted_values
        baseline_errors = actual_values - actual_values.mean()

    total_sum_squares = float(np.square(baseline_errors).sum())
    residual_sum_squares = float(np.square(errors).sum())
    r2 = (
        1 - residual_sum_squares / total_sum_squares
        if total_sum_squares > 0
        else float("nan")
    )
    return {
        "rmse": float(np.sqrt(np.mean(np.square(errors)))),
        "mae": float(np.mean(np.abs(errors))),
        "r2": r2,
    }

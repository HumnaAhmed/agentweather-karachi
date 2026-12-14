import numpy as np
import pandas as pd


def circular_difference(actual: np.ndarray, predicted: np.ndarray) -> np.ndarray:
    return (actual - predicted + 180) % 360 - 180


def degrees_from_components(sine: np.ndarray, cosine: np.ndarray) -> np.ndarray:
    degrees = np.rad2deg(np.arctan2(sine, cosine)) % 360
    # A tiny negative angle can round up to exactly 360.
    return np.where(degrees >= 360, 0.0, degrees)


def _paired(actual, predicted) -> tuple[np.ndarray, np.ndarray]:
    """Return both inputs as floats, keeping only rows where both are finite."""
    first = pd.to_numeric(pd.Series(actual), errors="coerce").to_numpy(dtype=float)
    second = pd.to_numeric(pd.Series(predicted), errors="coerce").to_numpy(dtype=float)
    if first.shape != second.shape:
        raise ValueError("Actual and predicted values must have matching shapes.")

    valid = np.isfinite(first) & np.isfinite(second)
    if not valid.any():
        raise ValueError("Metrics require at least one valid observation.")
    return first[valid], second[valid]


def _errors(actual, predicted, circular: bool) -> np.ndarray:
    first, second = _paired(actual, predicted)
    return circular_difference(first, second) if circular else first - second


def rmse(actual, predicted, *, circular: bool = False) -> float:
    return float(np.sqrt(np.mean(np.square(_errors(actual, predicted, circular)))))


def mae(actual, predicted, *, circular: bool = False) -> float:
    return float(np.mean(np.abs(_errors(actual, predicted, circular))))


def r2(actual, predicted, *, circular: bool = False) -> float:
    first, second = _paired(actual, predicted)
    if circular:
        radians = np.deg2rad(first)
        centre = degrees_from_components(np.sin(radians).mean(), np.cos(radians).mean())
        errors = circular_difference(first, second)
        spread = circular_difference(first, centre)
    else:
        errors = first - second
        spread = first - first.mean()

    total = float(np.square(spread).sum())
    if total <= 0:
        return float("nan")
    return 1 - float(np.square(errors).sum()) / total


def score(actual, predicted, column: str) -> dict[str, float]:
    """RMSE, MAE and R2 for one target; wind_dir also gets R2 on sin and cos."""
    circular = column == "wind_dir"
    result = {
        "rmse": rmse(actual, predicted, circular=circular),
        "mae": mae(actual, predicted, circular=circular),
        "r2": r2(actual, predicted, circular=circular),
    }
    if circular:
        first, second = (np.deg2rad(values) for values in _paired(actual, predicted))
        result["r2_sin"] = r2(np.sin(first), np.sin(second))
        result["r2_cos"] = r2(np.cos(first), np.cos(second))
    return result

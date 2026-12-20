"""Data drift (PSI, Kolmogorov-Smirnov) and model drift (error ratio). Pure functions.

No thresholds are built in; docs/drift_thresholds.md lists candidates.
"""

import numpy as np
import pandas as pd
from scipy.stats import ks_2samp

from agentweather.metrics import rmse


# Stops an empty bin from giving an infinite index.
MIN_SHARE = 1e-4


def _values(data) -> np.ndarray:
    values = pd.to_numeric(pd.Series(data), errors="coerce").to_numpy(dtype=float)
    values = values[np.isfinite(values)]
    if not values.size:
        raise ValueError("Drift needs at least one value in each window.")
    return values


def reference_edges(reference, bins: int = 10) -> np.ndarray:
    """Inner bin edges from the reference window's quantiles.

    Repeated quantiles are merged, so a mostly-zero variable gets fewer bins.
    """
    return np.unique(np.quantile(_values(reference), np.linspace(0, 1, bins + 1)[1:-1]))


def psi(reference, current, bins: int = 10) -> float:
    """Population stability index, with bins fixed from the reference window."""
    edges = reference_edges(reference, bins)
    shares = []
    for window in (reference, current):
        # A value equal to an edge falls in the lower bin.
        index = np.searchsorted(edges, _values(window), side="left")
        share = np.bincount(index, minlength=len(edges) + 1) / index.size
        shares.append(np.clip(share, MIN_SHARE, None))
    expected, actual = shares
    return float(np.sum((actual - expected) * np.log(actual / expected)))


def ks_test(reference, current) -> tuple[float, float]:
    """Two-sample Kolmogorov-Smirnov statistic and p-value."""
    result = ks_2samp(_values(reference), _values(current))
    return float(result.statistic), float(result.pvalue)


def with_wind_components(frame: pd.DataFrame, columns) -> tuple[pd.DataFrame, list[str]]:
    """Replace wind_dir by its sine and cosine, so 359 and 1 degrees are neighbours."""
    columns = list(columns)
    if "wind_dir" not in columns:
        return frame[columns], columns
    radians = np.deg2rad(pd.to_numeric(frame["wind_dir"], errors="coerce").astype(float))
    result = frame.assign(wind_dir_sin=np.sin(radians), wind_dir_cos=np.cos(radians))
    place = columns.index("wind_dir")
    columns[place : place + 1] = ["wind_dir_sin", "wind_dir_cos"]
    return result[columns], columns


def data_drift(reference: pd.DataFrame, current: pd.DataFrame, columns, bins: int = 10) -> pd.DataFrame:
    """PSI and KS for each column of two windows."""
    reference, names = with_wind_components(reference, columns)
    current, _ = with_wind_components(current, columns)
    rows = []
    for name in names:
        statistic, pvalue = ks_test(reference[name], current[name])
        rows.append(
            {"feature": name, "psi": psi(reference[name], current[name], bins),
             "ks": statistic, "ks_pvalue": pvalue}
        )
    return pd.DataFrame(rows)


def error_ratio(actual, predicted, validation_rmse: float, column: str) -> float:
    """Recent RMSE divided by the validation RMSE of the same target.

    wind_dir uses the shortest angle between the two directions, as the
    validation RMSE does.
    """
    if not validation_rmse > 0:
        raise ValueError("The validation RMSE must be above zero.")
    return rmse(actual, predicted, circular=column == "wind_dir") / validation_rmse

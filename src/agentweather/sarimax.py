"""SARIMAX with Fourier terms for the daily cycle, forecasting 24 hours ahead."""

import warnings
from dataclasses import dataclass

import numpy as np
import pandas as pd
from statsmodels.tsa.statespace.sarimax import SARIMAX

from agentweather import metrics
from agentweather.models_ml import clip_predictions
from agentweather.sources._common import TIME_COLUMN


HORIZON = 24
HARMONICS = 3
ORIGIN_HOURS = (0, 6, 12, 18)
CANDIDATES = (
    {"order": (2, 0, 1), "trend": "c"},
    {"order": (3, 0, 2), "trend": "c"},
    {"order": (2, 1, 1), "trend": "n"},
)


def at_origin_hours(frame: pd.DataFrame, hours: tuple[int, ...] = ORIGIN_HOURS) -> pd.DataFrame:
    return frame.loc[frame[TIME_COLUMN].dt.hour.isin(hours)]


def fourier_terms(times: pd.DatetimeIndex, harmonics: int = HARMONICS) -> np.ndarray:
    """Sine and cosine pairs of the 24 hour cycle. Known for any future time."""
    angle = 2 * np.pi * times.hour.to_numpy() / 24
    return np.column_stack(
        [wave(k * angle) for k in range(1, harmonics + 1) for wave in (np.sin, np.cos)]
    )


def component_series(series: pd.Series, column: str) -> list[pd.Series]:
    """The series to model: wind_dir is split into its sine and cosine."""
    values = series.astype(float)
    if column != "wind_dir":
        return [values]
    radians = np.deg2rad(values)
    return [np.sin(radians), np.cos(radians)]


def _model(values: pd.Series, spec: dict) -> SARIMAX:
    return SARIMAX(
        values.to_numpy(),
        exog=fourier_terms(values.index),
        order=spec["order"],
        trend=spec["trend"],
    )


def horizon_forecasts(result, times: pd.DatetimeIndex, horizon: int = HORIZON) -> np.ndarray:
    """For every time t, the forecast of t+horizon using observations up to t.

    Element t equals result.apply(data[:t+1]).forecast(horizon)[-1], but needs a
    single filter pass. The only input from t+horizon is its hour of day.
    """
    state_space = result.filter_results
    transition = state_space.transition[..., -1]
    intercept = state_space.state_intercept[:, -1]
    design = state_space.design[0, :, -1]

    power = np.eye(len(intercept))
    drift = np.zeros(len(intercept))
    for _ in range(horizon):
        drift = transition @ drift + intercept
        power = transition @ power

    states = power @ state_space.filtered_state + drift[:, None]
    # statsmodels orders the parameters as trend, exogenous, then ARMA.
    first = result.model.k_trend
    weights = result.params[first : first + result.model.k_exog]
    target_times = times + pd.Timedelta(hours=horizon)
    return design @ states + fourier_terms(target_times) @ weights


@dataclass
class FittedSarimax:
    column: str
    spec: dict
    # One parameter vector, or two (sine then cosine) for wind_dir.
    params: list
    converged: bool

    def predict(self, series: pd.Series) -> pd.Series:
        """Forecast target_<column> for every origin in an hourly series."""
        outputs = []
        for values, params in zip(component_series(series, self.column), self.params):
            result = _model(values, self.spec).filter(params)
            outputs.append(horizon_forecasts(result, series.index))
        if self.column == "wind_dir":
            combined = metrics.degrees_from_components(*outputs)
        else:
            combined = clip_predictions(outputs[0], self.column)
        return pd.Series(combined, index=series.index)


def fit_candidate(train: pd.Series, column: str, spec: dict, maxiter: int = 200) -> FittedSarimax:
    """Estimate parameters on the training period only."""
    params, converged = [], True
    for values in component_series(train, column):
        with warnings.catch_warnings():
            # Convergence is recorded below instead of printed.
            warnings.simplefilter("ignore")
            result = _model(values, spec).fit(disp=False, maxiter=maxiter)
        params.append(np.asarray(result.params))
        converged = converged and bool(result.mle_retvals.get("converged", False))
    return FittedSarimax(column, spec, params, converged)


def fit_sarimax(
    train: pd.Series,
    history: pd.Series,
    validation: pd.DataFrame,
    column: str,
    *,
    candidates=CANDIDATES,
) -> tuple[FittedSarimax, list[tuple[dict, float, bool]]]:
    """Keep the candidate with the lowest RMSE over the validation origins.

    ``history`` is the hourly series up to at least the last validation origin,
    indexed by time. ``validation`` holds those origins and their targets.
    """
    best, best_error, trials = None, float("inf"), []
    for spec in candidates:
        model = fit_candidate(train, column, spec)
        predicted = model.predict(history).reindex(validation[TIME_COLUMN])
        if predicted.isna().any():
            raise ValueError(f"Missing forecasts for some {column} origins.")
        error = metrics.rmse(
            validation[f"target_{column}"], predicted.to_numpy(), circular=column == "wind_dir"
        )
        trials.append((spec, error, model.converged))
        if error < best_error:
            best, best_error = model, error
    if best is None:
        raise ValueError(f"No candidate gave a finite validation error for {column}.")
    return best, trials

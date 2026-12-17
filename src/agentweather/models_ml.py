from dataclasses import dataclass

from itertools import product

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from agentweather import metrics
from agentweather.sources._common import TIME_COLUMN
from agentweather.store import EPOCH_COLUMN


RANDOM_STATE = 42
FAMILIES = ("ridge", "random_forest")
EXCLUDED_COLUMNS = (TIME_COLUMN, EPOCH_COLUMN, "city", "is_forecast_row")
# These average raw degrees, which is wrong around north.
EXCLUDED_PREFIXES = ("wind_dir_rolling_mean_", "wind_dir_rolling_std_")
SETTINGS = {
    "ridge": [{"alpha": float(f"{alpha:.3g}")} for alpha in np.logspace(-2, 4, 9)],
    "random_forest": [
        {"max_depth": depth, "min_samples_leaf": leaf}
        for depth, leaf in product((6, 10, None), (5, 10, 20, 40))
    ],
}
CLIP_RANGES = {
    "aqi": (0, 500),
    "humidity_pct": (0, 100),
    "precip_prob": (0, 100),
    "precip_mm": (0, None),
    "uv_index": (0, None),
    "wind_speed": (0, None),
}


def input_columns(frame: pd.DataFrame) -> list[str]:
    """Everything known at time t: no identifiers, timestamps, flag or targets."""
    return [
        column
        for column in frame.columns
        if column not in EXCLUDED_COLUMNS
        and not column.startswith(("target_", *EXCLUDED_PREFIXES))
    ]


def clip_predictions(values: np.ndarray, column: str) -> np.ndarray:
    if column not in CLIP_RANGES:
        return values
    return np.clip(values, *CLIP_RANGES[column])


@dataclass
class FittedModel:
    family: str
    column: str
    params: dict
    features: list[str]
    # One regressor, or two (sine then cosine) for wind_dir.
    estimators: list

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        inputs = frame[self.features].astype(float)
        outputs = [estimator.predict(inputs) for estimator in self.estimators]
        if self.column == "wind_dir":
            return metrics.degrees_from_components(*outputs)
        return clip_predictions(outputs[0], self.column)


def _new_estimator(family: str, params: dict, n_estimators: int):
    if family == "ridge":
        return make_pipeline(StandardScaler(), Ridge(**params))
    if family == "random_forest":
        return RandomForestRegressor(
            n_estimators=n_estimators, random_state=RANDOM_STATE, n_jobs=-1, **params
        )
    raise ValueError(f"Unknown model family: {family}")


def fit_model(
    train: pd.DataFrame,
    validation: pd.DataFrame,
    column: str,
    family: str,
    *,
    settings: list[dict] | None = None,
    n_estimators: int = 100,
) -> FittedModel:
    """Fit on train for each setting and keep the one with the lowest validation RMSE."""
    features = input_columns(train)
    # The first day of history has no complete lags or rolling windows.
    rows = train.dropna(subset=features)
    inputs = rows[features].astype(float)
    target = rows[f"target_{column}"].to_numpy(dtype=float)
    if column == "wind_dir":
        radians = np.deg2rad(target)
        targets = [np.sin(radians), np.cos(radians)]
    else:
        targets = [target]

    best, best_error = None, float("inf")
    for params in settings or SETTINGS[family]:
        estimators = [
            _new_estimator(family, params, n_estimators).fit(inputs, values) for values in targets
        ]
        if family == "random_forest":
            # Threads add the tree outputs in any order, which changes the last bits.
            for estimator in estimators:
                estimator.n_jobs = 1
        model = FittedModel(family, column, params, features, estimators)
        error = metrics.rmse(
            validation[f"target_{column}"],
            model.predict(validation),
            circular=column == "wind_dir",
        )
        if error < best_error:
            best, best_error = model, error
    if best is None:
        raise ValueError(f"No setting gave a finite validation error for {column}.")
    return best


def feature_importances(model: FittedModel) -> pd.Series:
    """Random Forest importances, averaged over sine and cosine for wind_dir."""
    values = np.mean([estimator.feature_importances_ for estimator in model.estimators], axis=0)
    return pd.Series(values, index=model.features).sort_values(ascending=False)

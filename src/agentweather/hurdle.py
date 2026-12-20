"""Two-part rain model: is the hour wet, and if so how much."""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor

from agentweather import metrics
from agentweather.models_ml import RANDOM_STATE, input_columns


THRESHOLDS = np.linspace(0, 1, 101)
SETTINGS = [
    {"max_depth": 6, "min_samples_leaf": 5},
    {"max_depth": 10, "min_samples_leaf": 20},
    {"max_depth": None, "min_samples_leaf": 5},
]


def combine(probability: np.ndarray, amount: np.ndarray, threshold: float) -> np.ndarray:
    return np.where(probability > threshold, amount, 0.0)


def best_threshold(probability, amount, actual, thresholds=THRESHOLDS) -> tuple[float, float]:
    """The first threshold with the lowest MAE, and that MAE."""
    errors = [metrics.mae(actual, combine(probability, amount, value)) for value in thresholds]
    position = int(np.argmin(errors))
    return float(thresholds[position]), errors[position]


@dataclass
class FittedHurdle:
    params: dict
    threshold: float
    features: list[str]
    classifier: object
    regressor: object

    def wet_probability(self, frame: pd.DataFrame) -> np.ndarray:
        return self.classifier.predict_proba(frame[self.features].astype(float))[:, 1]

    def amount(self, frame: pd.DataFrame) -> np.ndarray:
        return np.clip(self.regressor.predict(frame[self.features].astype(float)), 0, None)

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        return combine(self.wet_probability(frame), self.amount(frame), self.threshold)


def fit_hurdle(
    train: pd.DataFrame,
    validation: pd.DataFrame | None = None,
    *,
    settings: list[dict] | None = None,
    threshold: float | None = None,
    n_estimators: int = 100,
) -> FittedHurdle:
    """Choose the forest setting and the threshold by validation MAE.

    Without validation rows, one fixed setting and threshold must be given.
    """
    if validation is None and (threshold is None or len(settings or []) != 1):
        raise ValueError("A fixed fit needs one setting and a threshold.")
    features = input_columns(train)
    rows = train.dropna(subset=features)
    inputs = rows[features].astype(float)
    amount = rows["target_precip_mm"].to_numpy(dtype=float)
    wet = amount > 0

    best, best_error = None, float("inf")
    for params in settings or SETTINGS:
        shared = {"n_estimators": n_estimators, "random_state": RANDOM_STATE, "n_jobs": -1, **params}
        classifier = RandomForestClassifier(**shared).fit(inputs, wet)
        regressor = RandomForestRegressor(**shared).fit(inputs[wet], amount[wet])
        classifier.n_jobs = regressor.n_jobs = 1
        model = FittedHurdle(params, 0.0, features, classifier, regressor)
        if validation is None:
            model.threshold = threshold
            return model
        chosen, error = best_threshold(
            model.wet_probability(validation), model.amount(validation), validation["target_precip_mm"]
        )
        if error < best_error:
            model.threshold = chosen
            best, best_error = model, error
    return best

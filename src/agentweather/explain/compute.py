"""Explain one champion: global SHAP importance and a local LIME explanation."""

import logging

import numpy as np
import pandas as pd

from agentweather.config import TARGET_COLUMNS
from agentweather.explain import methods, table
from agentweather.lstm import INPUT_NAMES, OUTPUT_NAMES
from agentweather.sources._common import TIME_COLUMN


logger = logging.getLogger(__name__)

SAMPLE_ROWS = 168  # origin rows explained: the last 7 days
BACKGROUND_DAYS = 30  # one LSTM window a day, or the last 30 days of rows
LIME_TRAIN_ROWS = 60 * 24
LIME_LSTM_STEP = 6
LIME_TOP = 20  # local rows kept per method
# The unit of the target, which is the unit of a tree model's importance.
UNITS = {
    "aqi": "US AQI", "temperature_c": "C", "precip_mm": "mm", "precip_prob": "%",
    "humidity_pct": "%", "uv_index": "UV index", "wind_speed": "m/s", "wind_dir": "sin/cos",
}
SIN_COS = "sin/cos"


def _complete(frame: pd.DataFrame, features: list[str]) -> pd.DataFrame:
    return frame[features].astype(float).dropna()


def _newest_row(frame: pd.DataFrame, features: list[str]) -> np.ndarray:
    row = frame[features].astype(float).iloc[-1]
    if row.isna().any():
        raise ValueError("The newest feature row has missing values.")
    return row.to_numpy()


class _Rows:
    def __init__(self, target, version, created_at, origin_epoch):
        self.base = dict(created_at=created_at, origin_epoch=origin_epoch, metric=target,
                         model_name=f"karachi_{target}", model_version=version)
        self.rows: list[dict] = []

    def add(self, method, unit, values: pd.Series, names, sample_size, fit_score=None, keep=None):
        self.rows += table.rows_for(
            **self.base, method=method, unit=unit, values=values.to_dict(),
            feature_names=list(names), sample_size=sample_size, fit_score=fit_score, keep=keep,
        )


def _explain_row_model(target, model, frame, out: _Rows) -> None:
    """Ridge, random forest and the hurdle model: one row of inputs each."""
    features = model.features
    sample = _complete(frame, features).iloc[-SAMPLE_ROWS:]
    training = _complete(frame, features).iloc[-LIME_TRAIN_ROWS:]
    instance = _newest_row(frame, features)
    unit = UNITS[target]
    if hasattr(model, "classifier"):
        out.add("shap_wet_probability", "probability",
                methods.classifier_shap(model.classifier, sample), features, len(sample))
        out.add("shap_wet_amount", "mm", methods.tree_shap(model.regressor, sample),
                features, len(sample))
        weights, score = methods.lime_local(
            lambda x: model.wet_probability(pd.DataFrame(x, columns=features)),
            training.to_numpy(), instance, features)
        out.add("lime_wet_probability", "probability", weights, features, 1, score, LIME_TOP)
        return
    shap_values = []
    for estimator in model.estimators:
        if model.family == "ridge":
            shap_values.append(methods.linear_shap(estimator, sample, training))
        else:
            shap_values.append(methods.tree_shap(estimator, sample))
    out.add("shap", unit, sum(shap_values) / len(shap_values), features, len(sample))
    names = ("lime_sin", "lime_cos") if len(model.estimators) == 2 else ("lime",)
    for method, estimator in zip(names, model.estimators):
        weights, score = methods.lime_local(
            lambda x, e=estimator: e.predict(pd.DataFrame(x, columns=features)),
            training.to_numpy(), instance, features)
        out.add(method, unit, weights, features, 1, score, LIME_TOP)


def _explain_lstm(target, predictor, frame, out: _Rows) -> None:
    fit = predictor.model
    lookback = fit.lookback
    if target == "wind_dir":
        outputs = [OUTPUT_NAMES.index("target_wind_dir_sin"), OUTPUT_NAMES.index("target_wind_dir_cos")]
    else:
        outputs = [OUTPUT_NAMES.index(f"target_{target}")]
    unit = UNITS[target]
    windows = fit.windows(frame.iloc[-(SAMPLE_ROWS + lookback - 1):])
    background = fit.windows(frame.iloc[-(BACKGROUND_DAYS * 24 + lookback - 1):])[::24]
    try:
        values = methods.lstm_shap(fit.model, windows, background, outputs, fit.target_std,
                                   INPUT_NAMES)
        out.add("shap", unit, values, INPUT_NAMES, len(windows))
    except Exception as error:
        # A different method with its own name, so it is never shown as SHAP.
        logger.warning("SHAP failed for %s (%s); using permutation importance.", target,
                       type(error).__name__)
        _permutation(target, fit, frame, outputs, out)

    # LIME works on the window as 48 x 15 separate inputs; weights are summed per input.
    flat = [f"{name}@t-{lookback - 1 - step}" for step in range(lookback) for name in INPUT_NAMES]
    training = fit.windows(frame.iloc[-(LIME_TRAIN_ROWS + lookback - 1):])[::LIME_LSTM_STEP]
    instance = windows[-1].reshape(-1)
    for method, index in zip(("lime_sin", "lime_cos") if len(outputs) == 2 else ("lime",), outputs):
        def predict(x, index=index):
            batch = x.reshape(len(x), lookback, len(INPUT_NAMES)).astype("float32")
            raw = fit.model.predict(batch, batch_size=1024, verbose=0)
            return raw[:, index] * fit.target_std[index] + fit.target_mean[index]

        weights, score = methods.lime_local(predict, training.reshape(len(training), -1),
                                             instance, flat)
        per_input = weights.groupby(lambda name: name.split("@")[0]).sum()
        out.add(method, unit, per_input, INPUT_NAMES, 1, score, LIME_TOP)


def _permutation(target, fit, frame, outputs, out: _Rows) -> None:
    lookback = fit.lookback
    known = frame.iloc[-(24 + 120 + lookback - 1) : -24]
    windows = fit.windows(known)
    actual = known[f"target_{target}"].iloc[lookback - 1 :].to_numpy(dtype=float)

    def error(batch):
        raw = fit.model.predict(batch, batch_size=1024, verbose=0) * fit.target_std + fit.target_mean
        if target == "wind_dir":
            predicted = np.degrees(np.arctan2(raw[:, outputs[0]], raw[:, outputs[1]])) % 360
            return float(np.sqrt(np.mean(((actual - predicted + 180) % 360 - 180) ** 2)))
        return float(np.sqrt(np.mean((raw[:, outputs[0]] - actual) ** 2)))

    unit = "degrees of circular RMSE" if target == "wind_dir" else f"RMSE in {UNITS[target]}"
    out.add("permutation_importance", unit, methods.permutation_importance(error, windows, INPUT_NAMES),
            INPUT_NAMES, len(windows))


def explain_champion(target: str, predictor, version: int, frame: pd.DataFrame,
                     created_at: int) -> list[dict]:
    """Rows for one target; empty for a family that has no model to explain."""
    if target not in TARGET_COLUMNS:
        raise ValueError(f"Unknown target {target}.")
    frame = frame.sort_values(TIME_COLUMN).reset_index(drop=True)
    origin = int(pd.Timestamp(frame[TIME_COLUMN].iloc[-1]).timestamp())
    out = _Rows(target, version, created_at, origin)
    if predictor.family == "lstm":
        _explain_lstm(target, predictor, frame, out)
    elif predictor.family in ("random_forest", "ridge", "hurdle_rf"):
        _explain_row_model(target, predictor.model, frame, out)
    else:
        logger.warning("%s: a %s champion has no model to explain.", target, predictor.family)
    return out.rows

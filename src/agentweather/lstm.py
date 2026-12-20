"""One multi-output LSTM that reads the last 48 hours of base variables."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from agentweather import metrics
from agentweather.config import TARGET_COLUMNS
from agentweather.models_ml import clip_predictions
from agentweather.sources._common import TIME_COLUMN


LOOKBACK = 48
SEED = 42
WIND_COMPONENTS = ("wind_dir_sin", "wind_dir_cos")
BASE_COLUMNS = (
    *(column for column in TARGET_COLUMNS if column != "wind_dir"),
    *WIND_COMPONENTS,
    "pm2_5_ug_m3",
    "pm10_ug_m3",
)
INPUT_NAMES = (*BASE_COLUMNS, "hour_sin", "hour_cos", "day_of_year_sin", "day_of_year_cos")
OUTPUT_NAMES = (
    *(f"target_{column}" for column in TARGET_COLUMNS if column != "wind_dir"),
    *(f"target_{name}" for name in WIND_COMPONENTS),
)


def input_matrix(frame: pd.DataFrame) -> np.ndarray:
    times = frame[TIME_COLUMN]
    hour = 2 * np.pi * times.dt.hour.to_numpy() / 24
    day = 2 * np.pi * (times.dt.dayofyear.to_numpy() - 1) / 365.25
    radians = np.deg2rad(frame["wind_dir"].to_numpy(dtype=float))
    columns = {
        "wind_dir_sin": np.sin(radians),
        "wind_dir_cos": np.cos(radians),
        "hour_sin": np.sin(hour),
        "hour_cos": np.cos(hour),
        "day_of_year_sin": np.sin(day),
        "day_of_year_cos": np.cos(day),
    }
    return np.column_stack(
        [columns[name] if name in columns else frame[name].to_numpy(dtype=float) for name in INPUT_NAMES]
    )


def target_matrix(frame: pd.DataFrame) -> np.ndarray:
    radians = np.deg2rad(frame["target_wind_dir"].to_numpy(dtype=float))
    columns = {"target_wind_dir_sin": np.sin(radians), "target_wind_dir_cos": np.cos(radians)}
    return np.column_stack(
        [columns[name] if name in columns else frame[name].to_numpy(dtype=float) for name in OUTPUT_NAMES]
    )


def build_windows(values: np.ndarray, times: pd.Series, lookback: int = LOOKBACK) -> np.ndarray:
    """Window i holds rows i to i+lookback-1, so it ends at its own origin.

    Pass one split at a time, so that no window crosses the gap between splits.
    """
    if len(values) < lookback:
        raise ValueError("Not enough rows for one window.")
    if not times.diff().iloc[1:].eq(pd.Timedelta(hours=1)).all():
        raise ValueError("Rows must be consecutive hours.")
    windows = np.lib.stride_tricks.sliding_window_view(values, lookback, axis=0)
    return windows.transpose(0, 2, 1)


def _spread(values: np.ndarray) -> np.ndarray:
    deviation = values.std(axis=0)
    return np.where(deviation > 0, deviation, 1.0)


@dataclass
class FittedLstm:
    model: object
    input_mean: np.ndarray
    input_std: np.ndarray
    target_mean: np.ndarray
    target_std: np.ndarray
    lookback: int
    history: dict

    def windows(self, part: pd.DataFrame) -> np.ndarray:
        scaled = (input_matrix(part) - self.input_mean) / self.input_std
        return build_windows(scaled, part[TIME_COLUMN], self.lookback).astype("float32")

    def predict(self, part: pd.DataFrame) -> pd.DataFrame:
        """Predictions for every origin of a split that has a full window."""
        raw = self.model.predict(self.windows(part), batch_size=256, verbose=0)
        values = raw * self.target_std + self.target_mean
        outputs = dict(zip(OUTPUT_NAMES, values.T))
        result = pd.DataFrame({TIME_COLUMN: part[TIME_COLUMN].iloc[self.lookback - 1 :].to_numpy()})
        for column in TARGET_COLUMNS:
            if column == "wind_dir":
                result[column] = metrics.degrees_from_components(
                    outputs["target_wind_dir_sin"], outputs["target_wind_dir_cos"]
                )
            else:
                result[column] = clip_predictions(outputs[f"target_{column}"], column)
        return result


def fit_lstm(
    train: pd.DataFrame,
    validation: pd.DataFrame | None = None,
    *,
    lookback: int = LOOKBACK,
    units: int = 64,
    max_epochs: int = 40,
    batch_size: int = 64,
    patience: int = 5,
    verbose: int = 0,
) -> FittedLstm:
    # Imported here because TensorFlow is slow to load.
    import keras
    import tensorflow as tf

    keras.utils.set_random_seed(SEED)
    tf.config.experimental.enable_op_determinism()

    inputs = input_matrix(train)
    targets = target_matrix(train)[lookback - 1 :]
    fitted = FittedLstm(
        None,
        inputs.mean(axis=0),
        _spread(inputs),
        targets.mean(axis=0),
        _spread(targets),
        lookback,
        {},
    )

    def scaled_targets(part: pd.DataFrame) -> np.ndarray:
        values = target_matrix(part)[lookback - 1 :]
        return ((values - fitted.target_mean) / fitted.target_std).astype("float32")

    model = keras.Sequential(
        [
            keras.layers.Input((lookback, len(INPUT_NAMES))),
            keras.layers.LSTM(units),
            keras.layers.Dense(32, activation="relu"),
            keras.layers.Dense(len(OUTPUT_NAMES)),
        ]
    )
    model.compile(optimizer="adam", loss="mse")
    stopping = {}
    if validation is not None:
        stopping = {
            "validation_data": (fitted.windows(validation), scaled_targets(validation)),
            "callbacks": [
                keras.callbacks.EarlyStopping(patience=patience, restore_best_weights=True)
            ],
        }
    history = model.fit(
        fitted.windows(train),
        scaled_targets(train),
        epochs=max_epochs,
        batch_size=batch_size,
        verbose=verbose,
        **stopping,
    )
    fitted.model = model
    fitted.history = history.history
    return fitted

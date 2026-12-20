"""One predict interface over every model family, and how each is saved.

predict(frame, positions) returns the forecast of t+24h for the rows at those
positions. ``frame`` is the full hourly feature table in time order; nothing
after a row's own time is used for that row.
"""

from dataclasses import dataclass
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from agentweather.lstm import FittedLstm
from agentweather.sources._common import TIME_COLUMN


MODEL_FILE = "model.joblib"
LSTM_FILE = "lstm.keras"


@dataclass
class BaselinePredictor:
    column: str
    family = "baseline"

    def predict(self, frame: pd.DataFrame, positions) -> np.ndarray:
        return frame[self.column].iloc[positions].to_numpy(dtype=float)


@dataclass
class RowPredictor:
    """Ridge, Random Forest and the hurdle model: each row on its own."""

    column: str
    family: str
    model: object

    def predict(self, frame: pd.DataFrame, positions) -> np.ndarray:
        return np.asarray(self.model.predict(frame.iloc[positions]), dtype=float)


@dataclass
class SarimaxPredictor:
    column: str
    model: object
    family = "sarimax"

    def predict(self, frame: pd.DataFrame, positions) -> np.ndarray:
        series = frame.set_index(TIME_COLUMN)[self.column].iloc[: max(positions) + 1]
        return self.model.predict(series).iloc[positions].to_numpy(dtype=float)


@dataclass
class LstmPredictor:
    """One target's view of the shared multi-output network."""

    column: str
    model: FittedLstm
    family = "lstm"

    def predict(self, frame: pd.DataFrame, positions) -> np.ndarray:
        lookback = self.model.lookback
        if min(positions) < lookback - 1:
            raise ValueError(f"The LSTM needs {lookback - 1} rows before the first origin.")
        start = min(positions) - lookback + 1
        outputs = self.model.predict(frame.iloc[start : max(positions) + 1])
        offsets = [position - min(positions) for position in positions]
        return outputs[self.column].to_numpy(dtype=float)[offsets]


def save_predictor(predictor, folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    if predictor.family != "lstm":
        joblib.dump(predictor, folder / MODEL_FILE, compress=3)
        return
    fitted = predictor.model
    fitted.model.save(folder / LSTM_FILE)
    joblib.dump(
        {
            "column": predictor.column,
            "input_mean": fitted.input_mean,
            "input_std": fitted.input_std,
            "target_mean": fitted.target_mean,
            "target_std": fitted.target_std,
            "lookback": fitted.lookback,
        },
        folder / MODEL_FILE,
        compress=3,
    )


def load_predictor(folder: Path):
    """Only for folders this project wrote: joblib files can run code."""
    saved = joblib.load(folder / MODEL_FILE)
    if not isinstance(saved, dict):
        return saved
    import keras

    column = saved.pop("column")
    network = keras.models.load_model(folder / LSTM_FILE)
    return LstmPredictor(column, FittedLstm(network, history={}, **saved))

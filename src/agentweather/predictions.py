"""Stored validation and test predictions, so models can be compared later."""

from pathlib import Path

import pandas as pd

from agentweather.sources._common import TIME_COLUMN


PREDICTION_DIR = Path(__file__).resolve().parents[2] / "artifacts" / "predictions"


def save_predictions(name: str, parts: dict[str, pd.DataFrame], folder: Path = PREDICTION_DIR) -> Path:
    """Write one CSV. Each part holds a timestamp column and one column per target."""
    folder.mkdir(parents=True, exist_ok=True)
    frame = pd.concat([part.assign(split=split) for split, part in parts.items()], ignore_index=True)
    path = folder / f"{name}.csv"
    frame.to_csv(path, index=False)
    return path


def load_predictions(name: str, folder: Path = PREDICTION_DIR) -> dict[str, pd.DataFrame]:
    """Predictions per split, indexed by timestamp."""
    frame = pd.read_csv(folder / f"{name}.csv")
    frame[TIME_COLUMN] = pd.to_datetime(frame[TIME_COLUMN], utc=True)
    return {
        split: part.drop(columns="split").set_index(TIME_COLUMN)
        for split, part in frame.groupby("split")
    }

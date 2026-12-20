"""The next 24 hours for every target, from the newest 24 feature rows."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from agentweather.config import TARGET_COLUMNS
from agentweather.models_ml import clip_predictions
from agentweather.sources._common import TIME_COLUMN
from agentweather.splits import HORIZON
from agentweather.training import ordered_hourly


ROWS = 24


@dataclass
class Champion:
    predictor: object
    name: str
    version: int

    @property
    def family(self) -> str:
        return self.predictor.family


def model_name(column: str) -> str:
    return f"karachi_{column}"


def forecast_next_24h(champions: dict[str, Champion], feature_frame: pd.DataFrame) -> pd.DataFrame:
    """One row per target and hour. Each forecast uses nothing after its origin."""
    missing = [column for column in TARGET_COLUMNS if column not in champions]
    if missing:
        raise ValueError(f"No champion for: {', '.join(missing)}.")
    frame = ordered_hourly(feature_frame)
    if len(frame) < ROWS:
        raise ValueError(f"A forecast needs at least {ROWS} rows.")
    positions = list(range(len(frame) - ROWS, len(frame)))
    origins = frame[TIME_COLUMN].iloc[positions].reset_index(drop=True)

    parts = []
    for column in TARGET_COLUMNS:
        champion = champions[column]
        values = champion.predictor.predict(frame, positions)
        values = values % 360 if column == "wind_dir" else clip_predictions(values, column)
        if not np.isfinite(values).all():
            raise ValueError(f"The {column} forecast has missing values.")
        parts.append(
            pd.DataFrame(
                {
                    "target_time_utc": origins + HORIZON,
                    "metric": column,
                    "value": values,
                    "model_name": champion.name,
                    "model_version": champion.version,
                    "origin_time_utc": origins,
                }
            )
        )
    return pd.concat(parts, ignore_index=True)


def wide_table(forecast: pd.DataFrame) -> pd.DataFrame:
    """Hours as rows and metrics as columns, for printing."""
    table = forecast.pivot(index="target_time_utc", columns="metric", values="value")
    return table.loc[:, list(TARGET_COLUMNS)].round(2)

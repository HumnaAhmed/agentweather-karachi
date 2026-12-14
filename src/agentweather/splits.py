from typing import NamedTuple

import pandas as pd

from agentweather.config import TARGET_COLUMNS
from agentweather.sources._common import TIME_COLUMN


TARGET_NAMES = tuple(f"target_{column}" for column in TARGET_COLUMNS)
HORIZON = pd.Timedelta(hours=24)


class Split(NamedTuple):
    train: pd.DataFrame
    validation: pd.DataFrame
    test: pd.DataFrame


def training_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """Rows with every target known, in time order."""
    keep = ~frame["is_forecast_row"].astype(bool) & frame[list(TARGET_NAMES)].notna().all(axis=1)
    return frame.loc[keep].sort_values(TIME_COLUMN).reset_index(drop=True)


def chronological_split(
    frame: pd.DataFrame,
    train_share: float = 0.70,
    validation_share: float = 0.15,
) -> Split:
    data = training_frame(frame)
    first_validation = int(len(data) * train_share)
    first_test = int(len(data) * (train_share + validation_share))
    train = data.iloc[:first_validation]
    validation = data.iloc[first_validation:first_test]
    test = data.iloc[first_test:]
    if train.empty or validation.empty or test.empty:
        raise ValueError("Every split needs at least one row.")

    # A target reaches 24 hours ahead, so it must end before the next split starts.
    train = train.loc[train[TIME_COLUMN] + HORIZON < validation[TIME_COLUMN].iloc[0]]
    validation = validation.loc[validation[TIME_COLUMN] + HORIZON < test[TIME_COLUMN].iloc[0]]
    if train.empty or validation.empty:
        raise ValueError("A split is shorter than the 24 hour gap.")
    return Split(train, validation, test)


def describe_split(split: Split) -> list[tuple[str, str, str, int]]:
    """Name, first and last feature timestamp (UTC) and row count of each split."""
    return [
        (
            name,
            f"{part[TIME_COLUMN].iloc[0]:%Y-%m-%d %H:%M}",
            f"{part[TIME_COLUMN].iloc[-1]:%Y-%m-%d %H:%M}",
            len(part),
        )
        for name, part in zip(Split._fields, split)
    ]

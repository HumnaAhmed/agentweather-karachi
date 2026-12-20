"""Print the next 24 hours for all 8 metrics from the current Feature Store data."""

import argparse

import pandas as pd

from agentweather.config import TARGET_COLUMNS
from agentweather.forecast import Champion, forecast_next_24h, model_name, wide_table
from agentweather.registry import load_champions
from agentweather.sources._common import TIME_COLUMN
from agentweather.training import load_local_champions, read_features


def local_champions() -> dict:
    """The champions of the last local training run; version 0 marks them as unregistered."""
    return {
        column: Champion(predictor, model_name(column), 0)
        for column, predictor in load_local_champions().items()
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", action="store_true", help="use the last local training run")
    arguments = parser.parse_args()

    frame = read_features()
    champions = local_champions() if arguments.local else load_champions()
    forecast = forecast_next_24h(champions, frame)

    newest = frame[TIME_COLUMN].max()
    age = (pd.Timestamp.now(tz="UTC") - newest) / pd.Timedelta(hours=1)
    print(f"Newest feature row: {newest:%Y-%m-%d %H:%M} UTC, {age:.0f} hours old.")
    if age > 3:
        print("WARNING: the Feature Store is behind, so some of these hours are already past.")
    for column in TARGET_COLUMNS:
        champion = champions[column]
        print(f"  {champion.name}: {champion.family}, version {champion.version}")
    print(wide_table(forecast).to_string())


if __name__ == "__main__":
    main()

from pathlib import Path

import pandas as pd

from agentweather.alignment import align_hourly
from agentweather.baseline import regression_metrics
from agentweather.config import TARGET_COLUMNS
from agentweather.features import build_features
from agentweather.imputation import impute_missing
from agentweather.sources._common import TIME_COLUMN


ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"


def main() -> None:
    weather = pd.read_csv(RAW_DIR / "karachi_weather_2_years.csv")
    air_quality = pd.read_csv(RAW_DIR / "karachi_air_quality_2_years.csv")
    combined = (
        weather.set_index(TIME_COLUMN)
        .combine_first(air_quality.set_index(TIME_COLUMN))
        .reset_index()
    )
    frame = build_features(impute_missing(align_hourly(combined)))

    split_index = int(len(frame) * 0.8)
    validation = frame.iloc[split_index:]
    print("# Naive 24-hour baseline")
    print()
    print(f"- Total aligned rows: {len(frame)}.")
    print(f"- Validation split: rows {split_index} through {len(frame) - 1}.")
    print("- Validation includes the final 20% of rows; forecast rows are excluded.")
    print("- Wind direction uses signed circular differences in degrees.")
    print()
    print("| Target | Validation rows | RMSE | MAE | R2 |")
    print("|---|---:|---:|---:|---:|")
    for column in TARGET_COLUMNS:
        actual = validation[f"target_{column}"]
        predicted = validation[f"{column}_lag_24h"]
        metrics = regression_metrics(
            actual,
            predicted,
            circular=column == "wind_dir",
        )
        count = int((actual.notna() & predicted.notna()).sum())
        print(
            f"| `{column}` | {count} | {metrics['rmse']:.4f} | "
            f"{metrics['mae']:.4f} | {metrics['r2']:.4f} |"
        )


if __name__ == "__main__":
    main()

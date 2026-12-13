import logging
import sys
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

import pandas as pd
from pandas.testing import assert_frame_equal

from agentweather.alignment import align_hourly
from agentweather.features import build_features
from agentweather.imputation import impute_missing
from agentweather.sources._common import TIME_COLUMN
from agentweather.store import (
    EPOCH_COLUMN,
    get_or_create_feature_groups,
    login,
    prepare_feature_group_rows,
    to_stored_schema,
    upsert_rows,
)


ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
WEATHER_PATH = RAW_DIR / "karachi_weather_2_years.csv"
AIR_QUALITY_PATH = RAW_DIR / "karachi_air_quality_2_years.csv"

logging.disable(logging.CRITICAL)


def load_backfill() -> pd.DataFrame:
    weather = pd.read_csv(WEATHER_PATH)
    air_quality = pd.read_csv(AIR_QUALITY_PATH)
    for frame, path in (
        (weather, WEATHER_PATH),
        (air_quality, AIR_QUALITY_PATH),
    ):
        if TIME_COLUMN not in frame.columns:
            raise ValueError(f"{path.name} does not contain {TIME_COLUMN}.")

    combined = (
        weather.set_index(TIME_COLUMN)
        .combine_first(air_quality.set_index(TIME_COLUMN))
        .reset_index()
    )
    return impute_missing(align_hourly(combined))


def verify_readback(expected: pd.DataFrame, actual: pd.DataFrame) -> int:
    if len(actual) != len(expected):
        raise ValueError(
            f"Read-back row count {len(actual)} does not match {len(expected)}."
        )
    duplicate_count = int(actual[EPOCH_COLUMN].duplicated().sum())
    if duplicate_count:
        raise ValueError(f"Read-back contains {duplicate_count} duplicate timestamps.")

    expected_sorted = expected.sort_values(TIME_COLUMN).reset_index(drop=True)
    actual_sorted = actual.loc[:, expected.columns].sort_values(
        TIME_COLUMN
    ).reset_index(drop=True)
    positions = sorted({0, len(expected_sorted) // 2, len(expected_sorted) - 1})
    expected_samples = expected_sorted.iloc[positions].reset_index(drop=True)
    actual_samples = actual_sorted.iloc[positions].reset_index(drop=True)
    assert_frame_equal(
        expected_samples,
        actual_samples,
        check_dtype=False,
        check_exact=False,
        rtol=1e-9,
        atol=1e-9,
    )
    return duplicate_count


def main() -> int:
    try:
        observations = prepare_feature_group_rows(load_backfill())
        features = prepare_feature_group_rows(build_features(observations))
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            project = login()
            observation_group, feature_group = get_or_create_feature_groups(
                project.get_feature_store()
            )
            observations = to_stored_schema(observations, observation_group.features)
            features = to_stored_schema(features, feature_group.features)
            upsert_rows(observation_group, observations)
            upsert_rows(feature_group, features)
            observation_readback = observation_group.read(dataframe_type="pandas")
            feature_readback = feature_group.read(dataframe_type="pandas")
    except (FileNotFoundError, ValueError) as error:
        print(f"Feature-store upload failed: {error}", file=sys.stderr)
        return 1
    except Exception as error:
        print(
            "Feature-store upload failed: "
            f"{type(error).__name__}; Hopsworks details redacted.",
            file=sys.stderr,
        )
        return 1

    observation_duplicates = verify_readback(observations, observation_readback)
    feature_duplicates = verify_readback(features, feature_readback)
    print(
        f"Observations: written={len(observations)}, "
        f"read={len(observation_readback)}, "
        f"duplicate_timestamps={observation_duplicates}, sample_rows_match=yes"
    )
    print(
        f"Features: written={len(features)}, read={len(feature_readback)}, "
        f"duplicate_timestamps={feature_duplicates}, sample_rows_match=yes"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

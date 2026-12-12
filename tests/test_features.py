import numpy as np
import pandas as pd
import pytest

from agentweather.config import TARGET_COLUMNS
from agentweather.features import build_features
from agentweather.sources._common import TIME_COLUMN


def make_frame(rows=60):
    frame = pd.DataFrame(
        {
            TIME_COLUMN: pd.date_range(
                "2026-12-01T00:00:00Z",
                periods=rows,
                freq="h",
            )
        }
    )
    for offset, column in enumerate(TARGET_COLUMNS):
        frame[column] = np.arange(rows, dtype=float) + offset
    frame["wind_dir"] = np.arange(rows, dtype=float) % 360
    return frame


def test_features_at_a_time_do_not_change_when_a_later_value_spikes():
    source = make_frame()
    changed = source.copy()
    changed.loc[30, "temperature_c"] = 10000

    original_features = build_features(source)
    changed_features = build_features(changed)
    feature_columns = [
        column
        for column in original_features.columns
        if not column.startswith("target_") and column != "is_forecast_row"
    ]

    pd.testing.assert_frame_equal(
        original_features.loc[:29, feature_columns],
        changed_features.loc[:29, feature_columns],
    )


def test_targets_are_source_values_exactly_24_hours_ahead():
    source = make_frame()

    result = build_features(source)

    for column in TARGET_COLUMNS:
        assert result.loc[10, f"target_{column}"] == source.loc[34, column]


def test_last_24_rows_have_missing_targets_and_are_forecast_rows():
    result = build_features(make_frame())

    assert result.loc[36:, "is_forecast_row"].all()
    assert not result.loc[:35, "is_forecast_row"].any()
    for column in TARGET_COLUMNS:
        assert result.loc[36:, f"target_{column}"].isna().all()
        assert result.loc[:35, f"target_{column}"].notna().all()


def test_early_rows_without_history_are_missing_for_lag_diff_and_rolls():
    result = build_features(make_frame())

    assert pd.isna(result.loc[0, "temperature_c_diff_1h"])
    assert result.loc[:2, "temperature_c_diff_3h"].isna().all()
    assert result.loc[:1, "temperature_c_rolling_mean_3h"].isna().all()
    assert pd.isna(result.loc[1, "temperature_c_rolling_std_3h"])
    assert pd.notna(result.loc[2, "temperature_c_rolling_std_3h"])
    assert result.loc[:22, "temperature_c_rolling_mean_24h"].isna().all()
    assert pd.notna(result.loc[23, "temperature_c_rolling_mean_24h"])
    assert result.loc[:23, "temperature_c_lag_24h"].isna().all()
    assert result.loc[24, "temperature_c_lag_24h"] == make_frame().loc[0, "temperature_c"]


def test_short_input_marks_all_rows_as_forecast_rows():
    result = build_features(make_frame(rows=12))

    assert result["is_forecast_row"].all()
    assert result[[f"target_{column}" for column in TARGET_COLUMNS]].isna().all().all()


@pytest.mark.parametrize(
    "timestamps",
    [
        ["2026-12-01T00:00:00Z", "2026-12-01T00:00:00Z"],
        ["2026-12-01T00:00:00Z", "2026-12-01T02:00:00Z"],
    ],
)
def test_non_hourly_or_duplicate_timestamps_are_rejected(timestamps):
    source = make_frame(rows=2)
    source[TIME_COLUMN] = timestamps

    with pytest.raises(ValueError, match="timestamps"):
        build_features(source)

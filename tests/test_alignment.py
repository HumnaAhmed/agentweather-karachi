import logging

import pandas as pd

from agentweather.alignment import align_hourly, report_gaps
from agentweather.config import TARGET_COLUMNS
from agentweather.sources._common import TIME_COLUMN


def test_one_hour_aligns_to_its_timestamp_and_values():
    source = pd.DataFrame(
        {
            TIME_COLUMN: ["2026-12-10T12:00:00Z"],
            "temperature_c": [21.5],
        }
    )

    aligned = align_hourly(source)

    assert len(aligned) == 1
    assert aligned.loc[0, TIME_COLUMN] == pd.Timestamp("2026-12-10T12:00:00Z")
    assert aligned.loc[0, "temperature_c"] == 21.5
    assert set(TARGET_COLUMNS).issubset(aligned.columns)
    assert pd.isna(aligned.loc[0, "aqi"])


def test_duplicate_timestamps_keep_latest_and_log_count(caplog):
    source = pd.DataFrame(
        {
            TIME_COLUMN: [
                "2026-12-10T12:00:00Z",
                "2026-12-10T12:00:00Z",
            ],
            "temperature_c": [20.0, 22.0],
        }
    )

    with caplog.at_level(logging.WARNING):
        aligned = align_hourly(source)

    assert len(aligned) == 1
    assert aligned.loc[0, "temperature_c"] == 22.0
    assert "Removed 1 duplicate" in caplog.text


def test_missing_hour_is_inserted_with_nan_source_value():
    source = pd.DataFrame(
        {
            TIME_COLUMN: [
                "2026-12-10T12:00:00Z",
                "2026-12-10T14:00:00Z",
            ],
            "temperature_c": [20.0, 22.0],
        }
    )

    aligned = align_hourly(source)

    assert len(aligned) == 3
    assert pd.isna(aligned.loc[1, "temperature_c"])
    assert aligned.loc[1, TIME_COLUMN] == pd.Timestamp("2026-12-10T13:00:00Z")


def test_alignment_timestamps_are_timezone_aware_utc():
    source = pd.DataFrame({TIME_COLUMN: ["2026-12-10T12:00:00+05:00"]})

    aligned = align_hourly(source)

    assert str(aligned[TIME_COLUMN].dt.tz) == "UTC"
    assert aligned.loc[0, TIME_COLUMN] == pd.Timestamp("2026-12-10T07:00:00Z")


def test_report_gaps_returns_each_missing_run():
    source = pd.DataFrame(
        {
            TIME_COLUMN: pd.date_range(
                "2026-12-10T12:00:00Z", periods=4, freq="h"
            ),
            "temperature_c": [20.0, None, None, 22.0],
        }
    )

    gaps = report_gaps(source)

    assert gaps["temperature_c"] == [
        {
            "start": pd.Timestamp("2026-12-10T13:00:00Z"),
            "end": pd.Timestamp("2026-12-10T14:00:00Z"),
            "length_hours": 2,
        }
    ]

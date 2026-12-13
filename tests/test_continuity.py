import numpy as np
import pandas as pd

from agentweather.config import TARGET_COLUMNS
from agentweather.sources._common import TIME_COLUMN
from scripts.check_continuity import check_targets, find_gaps


def _features(hours):
    frame = pd.DataFrame(
        {TIME_COLUMN: pd.date_range("2026-01-01", periods=hours, freq="h", tz="UTC")}
    )
    for column in TARGET_COLUMNS:
        frame[column] = np.arange(hours, dtype=float)
        frame[f"target_{column}"] = frame[column].shift(-24)
    frame["is_forecast_row"] = np.arange(hours) >= hours - 24
    return frame


def test_find_gaps_reports_start_end_and_length():
    times = pd.date_range("2026-01-01", periods=10, freq="h", tz="UTC")

    gaps = find_gaps(pd.Series(times.delete([2, 3, 4, 7])))

    assert gaps == [(times[2], times[4], 3), (times[7], times[7], 1)]


def test_check_targets_accepts_a_complete_frame():
    result = check_targets(_features(72))

    assert len(result["empty_old"]) == 0
    assert len(result["stale"]) == 0
    assert result["recent_rows"] == 24
    assert result["recent_with_target"] == 0
    assert result["recent_not_flagged"] == 0


def test_check_targets_finds_empty_and_stale_targets():
    frame = _features(72)
    frame.loc[3, "target_aqi"] = np.nan
    frame.loc[5, "target_temperature_c"] = -1.0
    frame.loc[6, "is_forecast_row"] = True

    result = check_targets(frame)

    assert result["empty_old"].tolist() == [frame.loc[3, TIME_COLUMN]]
    assert result["stale"].tolist() == [frame.loc[5, TIME_COLUMN]]
    assert result["old_forecast_flags"] == 1


def test_check_targets_treats_360_and_0_degrees_as_equal():
    frame = _features(72)
    frame["target_wind_dir"] = frame["wind_dir"].shift(-24)
    frame.loc[30, "wind_dir"] = 0.0
    frame.loc[6, "target_wind_dir"] = 360.0

    assert len(check_targets(frame)["stale"]) == 0

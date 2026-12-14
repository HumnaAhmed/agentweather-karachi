import numpy as np
import pandas as pd

from agentweather.sources._common import TIME_COLUMN
from agentweather.splits import TARGET_NAMES, chronological_split


def make_frame(rows=1000):
    frame = pd.DataFrame(
        {TIME_COLUMN: pd.date_range("2025-01-01", periods=rows, freq="h", tz="UTC")}
    )
    for name in TARGET_NAMES:
        frame[name] = np.arange(rows, dtype=float)
    frame["is_forecast_row"] = np.arange(rows) >= rows - 24
    frame.loc[frame["is_forecast_row"], list(TARGET_NAMES)] = np.nan
    return frame


def test_split_keeps_time_order_and_a_24_hour_gap():
    split = chronological_split(make_frame().sample(frac=1, random_state=0))

    for part in split:
        assert part[TIME_COLUMN].is_monotonic_increasing
    for earlier, later in ((split.train, split.validation), (split.validation, split.test)):
        last_target_time = earlier[TIME_COLUMN].max() + pd.Timedelta(hours=24)
        assert last_target_time < later[TIME_COLUMN].min()


def test_split_sizes_leave_out_forecast_rows_and_gaps():
    split = chronological_split(make_frame())

    # 976 rows with targets, cut at 683 and 829.
    assert [len(part) for part in split] == [683 - 24, 829 - 683 - 24, 976 - 829]
    assert not split.test["is_forecast_row"].any()


def test_rows_with_an_empty_target_are_dropped():
    frame = make_frame()
    frame.loc[900, TARGET_NAMES[0]] = np.nan

    split = chronological_split(frame)

    assert frame.loc[900, TIME_COLUMN] not in set(split.test[TIME_COLUMN])

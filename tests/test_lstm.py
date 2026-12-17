import numpy as np
import pandas as pd
import pytest

from agentweather.config import TARGET_COLUMNS
from agentweather.lstm import (
    INPUT_NAMES,
    OUTPUT_NAMES,
    build_windows,
    fit_lstm,
    input_matrix,
    target_matrix,
)


def make_frame(rows=120):
    frame = pd.DataFrame(
        {"timestamp_utc": pd.date_range("2025-01-01", periods=rows, freq="h", tz="UTC")}
    )
    wave = np.sin(np.arange(rows) / 4)
    for column in (*TARGET_COLUMNS, "pm2_5_ug_m3", "pm10_ug_m3"):
        frame[column] = 10 + wave
    for column in TARGET_COLUMNS:
        frame[f"target_{column}"] = 10 + wave
    return frame


def test_matrix_and_window_shapes():
    frame = make_frame()

    windows = build_windows(input_matrix(frame), frame["timestamp_utc"], lookback=48)

    assert windows.shape == (73, 48, len(INPUT_NAMES))
    assert target_matrix(frame).shape == (120, len(OUTPUT_NAMES))
    assert len(OUTPUT_NAMES) == 9


def test_a_window_ends_at_its_origin_and_never_sees_later_rows():
    frame = make_frame()
    changed = frame.copy()
    changed.loc[60:, "aqi"] = 999.0

    before = build_windows(input_matrix(frame), frame["timestamp_utc"], lookback=48)
    after = build_windows(input_matrix(changed), changed["timestamp_utc"], lookback=48)

    # Window 12 covers rows 12 to 59, the last one before the change.
    np.testing.assert_array_equal(before[:13], after[:13])
    assert not np.array_equal(before[13], after[13])
    np.testing.assert_array_equal(before[0, -1], input_matrix(frame)[47])


def test_a_window_cannot_cross_a_gap():
    frame = make_frame().drop(index=range(50, 74)).reset_index(drop=True)

    with pytest.raises(ValueError, match="consecutive"):
        build_windows(input_matrix(frame), frame["timestamp_utc"], lookback=48)


def test_tiny_training_run_predicts_every_full_window():
    frame = make_frame()

    fitted = fit_lstm(frame.iloc[:80], frame.iloc[80:], lookback=12, units=4, max_epochs=1)
    result = fitted.predict(frame.iloc[80:])

    assert len(result) == 40 - 11
    assert set(TARGET_COLUMNS) <= set(result.columns)
    assert result["wind_dir"].between(0, 360).all()
    assert (result["precip_mm"] >= 0).all()

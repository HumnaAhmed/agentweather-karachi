import numpy as np
import pandas as pd
import pytest

from agentweather import eda
from agentweather.sources._common import TIME_COLUMN


def _frame(hours, start="2026-01-01T19:00:00Z"):
    # 19:00 UTC is midnight in Karachi, so each 24 rows form one local day.
    return pd.DataFrame(
        {TIME_COLUMN: pd.date_range(start, periods=hours, freq="h")}
    )


def test_summary_missing_imputed_and_outliers():
    frame = pd.DataFrame(
        {"aqi": [1.0, 2.0, 3.0, 4.0, 100.0, np.nan], "aqi_imputed": [True] + [False] * 5}
    )

    assert eda.summary_stats(frame["aqi"])["median"] == 3.0
    shares = eda.missing_and_imputed(frame, "aqi")
    assert shares == {"missing_share": 1 / 6, "imputed_share": 1 / 6}
    outliers = eda.iqr_outliers(frame["aqi"])
    assert (outliers["count"], outliers["upper_fence"]) == (1, 7.0)


def test_daily_values_keep_only_complete_local_days():
    frame = _frame(50)
    frame["x"] = np.repeat([1.0, 3.0, 9.0], [24, 24, 2])

    daily = eda.daily_values(frame, "x")

    assert daily.tolist() == [1.0, 3.0]
    assert daily.index[0] == pd.Timestamp("2026-01-02")
    assert eda.day_to_day_change(daily) == 2.0


def test_profile_uses_local_hours_and_circular_mean():
    frame = _frame(48)
    frame["wind_dir"] = np.tile([350.0, 10.0], 24)
    frame["x"] = np.tile(np.arange(24.0), 2)

    assert eda.profile(frame, "x", "hour")[0] == 0.0
    direction, length = eda.circular_mean(frame["wind_dir"])
    assert min(direction, 360 - direction) == pytest.approx(0, abs=1e-9)
    assert length == pytest.approx(np.cos(np.deg2rad(10)))


def test_day_to_day_change_of_directions_wraps_around_north():
    daily = pd.Series([350.0, 10.0], index=pd.date_range("2026-01-01", periods=2))

    assert eda.day_to_day_change(daily, circular=True) == pytest.approx(20)


def test_autocorrelation_of_a_daily_cycle():
    values = pd.Series(np.sin(2 * np.pi * np.arange(24 * 20) / 24))

    result = eda.autocorrelations(values)

    assert result["lag_24h"] == pytest.approx(1)
    assert result["lag_1h"] == pytest.approx(np.cos(2 * np.pi / 24), abs=0.01)


def test_adf_separates_noise_from_a_random_walk():
    noise = pd.Series(np.random.default_rng(0).normal(size=500))

    assert eda.adf_test(noise, max_lag=5)["p_value"] < 0.01
    assert eda.adf_test(noise.cumsum(), max_lag=5)["p_value"] > 0.05


def test_category_shares_round_before_binning():
    shares = eda.category_shares(pd.Series([50.4, 50.6, 101.0, 301.0]), eda.AQI_CATEGORIES)

    assert shares["Good"] == 0.25
    assert shares["Moderate"] == 0.25
    assert shares["Unhealthy for Sensitive Groups"] == 0.25
    assert shares["Hazardous"] == 0.25
    assert eda.share_above(pd.Series([100.0, 101.0]), 100) == 0.5


def test_wet_shares_count_hours_and_days():
    frame = _frame(48)
    frame["precip_mm"] = 0.0
    frame.loc[3, "precip_mm"] = 1.0

    shares = eda.wet_shares(frame)

    assert shares["wet_hours"] == 1
    assert shares["wet_day_share"] == 0.5


def test_auc_is_one_for_perfect_and_half_for_no_separation():
    wet = pd.Series([False, False, True, True])

    assert eda.auc(pd.Series([0, 10, 80, 90]), wet) == 1.0
    assert eda.auc(pd.Series([5, 5, 5, 5]), wet) == 0.5


def test_uv_night_zeros():
    frame = _frame(24)
    local_hour = eda.local_times(frame).dt.hour
    frame["uv_index"] = np.where(local_hour.between(9, 15), 8.0, 0.0)

    result = eda.uv_night_and_day(frame)

    assert result["night_zero_share"] == 1.0
    assert 0.3 < result["night_hour_share"] < 0.7
    assert result["daytime_categories"]["Very High"] > 0.4

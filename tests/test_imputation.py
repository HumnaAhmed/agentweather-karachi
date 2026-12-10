import numpy as np
import pandas as pd
import pytest

from agentweather.imputation import impute_missing
from agentweather.sources._common import TIME_COLUMN


LINEAR_COLUMNS = [
    ("temperature_c", 3),
    ("humidity_pct", 3),
    ("wind_speed", 3),
    ("aqi", 6),
    ("pm2_5_ug_m3", 6),
    ("pm10_ug_m3", 6),
    ("precip_prob", 3),
]


def make_frame(column, gap, left=0.0, right=6.0, start="2026-12-10T06:00:00Z"):
    length = gap + 2
    values = [left] + [np.nan] * gap + [right]
    return pd.DataFrame(
        {
            TIME_COLUMN: pd.date_range(start, periods=length, freq="h"),
            column: values,
        }
    )


@pytest.mark.parametrize(("column", "limit"), LINEAR_COLUMNS)
@pytest.mark.parametrize("gap", [1, 3, 5])
def test_linear_columns_fill_only_gaps_within_their_limit(column, limit, gap):
    source = make_frame(column, gap)

    result = impute_missing(source)

    if gap <= limit:
        assert result[column].iloc[1:-1].notna().all()
        assert result[f"{column}_imputed"].iloc[1:-1].all()
    else:
        assert result[column].iloc[1:-1].isna().all()
        assert not result[f"{column}_imputed"].iloc[1:-1].any()
    assert not result[f"{column}_imputed"].iloc[[0, -1]].any()


@pytest.mark.parametrize("gap", [1, 3, 5])
def test_wind_direction_uses_components_and_respects_gap_limit(gap):
    source = make_frame("wind_dir", gap, left=359.0, right=1.0)

    result = impute_missing(source)

    if gap <= 3:
        assert result["wind_dir"].iloc[1:-1].notna().all()
        assert result["wind_dir_imputed"].iloc[1:-1].all()
        angles = result["wind_dir"].iloc[1:-1].to_numpy()
        assert np.minimum(angles, 360 - angles).max() < 1
    else:
        assert result["wind_dir"].iloc[1:-1].isna().all()
        assert not result["wind_dir_imputed"].iloc[1:-1].any()


def test_wind_direction_wrap_359_to_1_stays_near_north():
    source = pd.DataFrame(
        {
            TIME_COLUMN: pd.date_range("2026-12-10T06:00:00Z", periods=3, freq="h"),
            "wind_dir": [359.0, np.nan, 1.0],
        }
    )

    result = impute_missing(source)

    assert result.loc[1, "wind_dir"] < 1e-6
    assert result.loc[1, "wind_dir_imputed"]


@pytest.mark.parametrize("gap", [1, 3, 5])
def test_precipitation_only_fills_short_gaps_between_zero_hours(gap):
    source = make_frame("precip_mm", gap, left=0.0, right=0.0)

    result = impute_missing(source)

    if gap <= 3:
        assert (result["precip_mm"].iloc[1:-1] == 0).all()
        assert result["precip_mm_imputed"].iloc[1:-1].all()
    else:
        assert result["precip_mm"].iloc[1:-1].isna().all()
        assert not result["precip_mm_imputed"].iloc[1:-1].any()


def test_precipitation_gap_with_nonzero_surrounding_hours_stays_missing():
    source = make_frame("precip_mm", 1, left=0.0, right=2.0)

    result = impute_missing(source)

    assert pd.isna(result.loc[1, "precip_mm"])
    assert not result.loc[1, "precip_mm_imputed"]


@pytest.mark.parametrize("gap", [1, 3, 5])
def test_daytime_uv_interpolates_only_short_gaps(gap):
    source = make_frame("uv_index", gap, left=2.0, right=8.0)

    result = impute_missing(source)

    if gap <= 3:
        assert result["uv_index"].iloc[1:-1].notna().all()
        assert result["uv_index_imputed"].iloc[1:-1].all()
    else:
        assert result["uv_index"].iloc[1:-1].isna().all()
        assert not result["uv_index_imputed"].iloc[1:-1].any()


def test_uv_is_zero_at_night_and_flagged_as_imputed():
    source = pd.DataFrame(
        {
            TIME_COLUMN: pd.to_datetime(["2026-12-10T00:00:00Z"]),
            "uv_index": [np.nan],
        }
    )

    result = impute_missing(source)

    assert result.loc[0, "uv_index"] == 0
    assert result.loc[0, "uv_index_imputed"]


def test_imputation_does_not_modify_input_and_flags_only_filled_values():
    source = make_frame("temperature_c", 1)
    original = source.copy(deep=True)

    result = impute_missing(source)

    pd.testing.assert_frame_equal(source, original)
    assert not result.loc[0, "temperature_c_imputed"]
    assert result.loc[1, "temperature_c_imputed"]
    assert not result.loc[2, "temperature_c_imputed"]

import numpy as np
import pandas as pd
import pytest

from agentweather import drift


RNG = np.random.default_rng(0)
SAMPLE = RNG.normal(25, 3, 2000)


def test_identical_windows_give_about_zero():
    assert drift.psi(SAMPLE, SAMPLE) == pytest.approx(0, abs=1e-12)
    assert drift.ks_test(SAMPLE, SAMPLE) == (0.0, 1.0)


def test_a_shifted_window_stands_out():
    shifted = SAMPLE + 3
    assert drift.psi(SAMPLE, shifted) > 0.5
    statistic, pvalue = drift.ks_test(SAMPLE, shifted)
    assert statistic > 0.3 and pvalue < 0.001


def test_bins_come_from_the_reference_window():
    edges = drift.reference_edges(SAMPLE)
    assert len(edges) == 9
    assert edges == pytest.approx(np.quantile(SAMPLE, np.arange(0.1, 1.0, 0.1)))


def test_a_mostly_zero_variable_still_shows_more_rain():
    dry = np.r_[np.zeros(95), np.ones(5)]
    wet = np.r_[np.zeros(50), np.ones(50)]
    assert len(drift.reference_edges(dry)) == 1
    assert drift.psi(dry, wet) > 0.5


def test_wind_direction_is_circular():
    north_west = pd.DataFrame({"wind_dir": [357.0, 358.0, 359.0] * 20})
    north_east = pd.DataFrame({"wind_dir": [1.0, 2.0, 3.0] * 20})
    south = pd.DataFrame({"wind_dir": [179.0, 180.0, 181.0] * 20})
    near = drift.data_drift(north_west, north_east, ["wind_dir"]).set_index("feature")
    far = drift.data_drift(north_west, south, ["wind_dir"]).set_index("feature")
    assert list(near.index) == ["wind_dir_sin", "wind_dir_cos"]
    # Either side of north the cosine hardly moves; south flips it.
    assert near.loc["wind_dir_cos", "ks"] < far.loc["wind_dir_cos", "ks"] == 1.0

    _, names = drift.with_wind_components(south, ["wind_dir"])
    cosines = drift.with_wind_components(pd.DataFrame({"wind_dir": [359.0, 1.0]}), ["wind_dir"])[0]
    assert cosines["wind_dir_cos"].iloc[0] == pytest.approx(cosines["wind_dir_cos"].iloc[1])


def test_error_ratio():
    assert drift.error_ratio([10, 14], [12, 12], 2.0, "temperature_c") == pytest.approx(1.0)
    assert drift.error_ratio([359, 1], [1, 359], 2.0, "wind_dir") == pytest.approx(1.0)
    with pytest.raises(ValueError):
        drift.error_ratio([1], [1], 0.0, "aqi")
    with pytest.raises(ValueError):
        drift.psi([], SAMPLE)

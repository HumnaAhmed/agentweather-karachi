import numpy as np
import pandas as pd
import pytest

from agentweather.agents import drift_config as config
from agentweather.config import TARGET_COLUMNS
from scripts import drift_explore_agent_windows as explore


def history(hours=1000):
    rng = np.random.default_rng(0)
    times = pd.date_range("2026-01-01", periods=hours, freq="h", tz="UTC")
    data = {c: rng.normal(50, 5, hours) for c in (*TARGET_COLUMNS, "pm2_5_ug_m3", "pm10_ug_m3")}
    data["wind_dir"] = rng.uniform(0, 360, hours)
    return pd.DataFrame({"timestamp_utc": times, **data})


def test_data_checks_use_the_agents_windows_every_three_hours():
    frame = history(400)
    checks = explore.data_checks(frame)
    both = config.RECENT_HOURS + config.REFERENCE_HOURS
    assert (checks["time"].dt.hour % 3 == 0).all()
    assert checks["time"].min() >= frame["timestamp_utc"].iloc[both - 1]
    assert checks["feature"].nunique() == 11 and {"psi", "ks"} <= set(checks.columns)


def test_ratio_checks_cover_every_target_and_start_late_enough():
    frame = history(1000)
    ratios = explore.ratio_checks(frame)
    assert set(ratios["feature"]) == set(TARGET_COLUMNS)
    first = config.RECENT_HOURS + explore.REFERENCE_MODEL_HOURS + 24
    assert ratios["time"].min() >= frame["timestamp_utc"].iloc[first - 1]


def test_shares_count_checks_runs_and_days():
    times = pd.to_datetime(["2026-01-01 00:00", "2026-01-01 00:00", "2026-01-01 03:00",
                            "2026-01-01 03:00", "2026-01-02 00:00", "2026-01-02 00:00"], utc=True)
    table = pd.DataFrame({"time": times, "feature": ["a", "b"] * 3, "psi": [5, 0, 0, 0, 0, 0]})
    share = explore.shares(table, "psi", {"a": 1.0, "b": 1.0})
    assert share == {"checks": pytest.approx(1 / 6), "runs": pytest.approx(1 / 3), "days": 0.5}

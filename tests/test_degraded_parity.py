"""Features built in memory against the features the ingestion stores.

The first test is offline and exact: the same source data must give the same rows.
The second compares with the real karachi_features rows. It only reads, needs the
Hopsworks variables and Open-Meteo, and runs when AGENTWEATHER_LIVE_PARITY=1.
"""

import functools
import os

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("langgraph")

from agentweather import ingest, store, training  # noqa: E402
from agentweather.agents import degraded  # noqa: E402
from agentweather.sources import open_meteo  # noqa: E402
from tests.agent_fakes import NOW  # noqa: E402
from tests.test_degraded import source_frame  # noqa: E402


def differences(stored: pd.DataFrame, built: pd.DataFrame) -> pd.DataFrame:
    """Per feature: the largest and the mean absolute difference on shared hours."""
    both = stored.merge(built, on="timestamp_utc", suffixes=("_stored", "_built"))
    assert len(both) >= 24, "not enough shared hours to compare"
    found = {}
    for column in built.columns.drop(["timestamp_utc", "city"]):
        first = pd.to_numeric(both[f"{column}_stored"]).astype("float64")
        second = pd.to_numeric(both[f"{column}_built"]).astype("float64")
        gap = (first - second).abs().dropna()
        if column in ("wind_dir", "target_wind_dir") or column.startswith("wind_dir_diff"):
            gap = np.minimum(gap, 360 - gap)
        found[column] = (gap.max(), gap.mean())
    return pd.DataFrame(found, index=["max", "mean"]).T


def test_the_same_source_gives_the_same_features():
    source = source_frame()
    _, hourly, _ = ingest.prepare_ingestion_batch(source, NOW)
    stored = store.to_stored_schema(hourly)
    _, built = degraded.build_in_memory(lambda: source, NOW)
    # The stored rows of the newest 24 hours have no target yet, and neither have these.
    assert differences(stored, built)["max"].fillna(0).max() < 1e-9


# Largest difference accepted for one hour. Open-Meteo revises recent hours, so
# these were set from the run of 24 December 2026 (docs/degraded_mode.md), with room.
TOLERANCE = {
    "temperature_c": 1.5, "precip_mm": 1.0, "precip_prob": 20, "humidity_pct": 5,
    "wind_speed": 1.0, "wind_dir": 20, "aqi": 20, "uv_index": 1.0,
    "pm2_5_ug_m3": 30, "pm10_ug_m3": 45,
}


@pytest.mark.skipif(os.environ.get("AGENTWEATHER_LIVE_PARITY") != "1",
                    reason="reads Hopsworks and Open-Meteo; set AGENTWEATHER_LIVE_PARITY=1")
def test_in_memory_features_match_the_stored_features():
    stored = training.read_features()
    fetcher = functools.partial(open_meteo.fetch_open_meteo_recent, past_days=degraded.PAST_DAYS)
    _, built = degraded.build_in_memory(fetcher, pd.Timestamp.now(tz="UTC"))
    found = differences(stored, built)
    print(found.round(4).to_string())
    for column, limit in TOLERANCE.items():
        assert found.at[column, "max"] <= limit, column
        # Revisions touch few hours, so the average difference stays far smaller.
        assert found.at[column, "mean"] <= limit / 10, column
    for column in ("hour", "day", "month", "day_of_week", "hour_sin", "hour_cos"):
        assert found.at[column, "max"] < 1e-9, column

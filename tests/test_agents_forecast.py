import numpy as np
import pandas as pd
import pytest

from agentweather import logstore
from agentweather.agents import forecast_agent as fa
from agentweather.config import TARGET_COLUMNS
from agentweather.forecast import Champion
from tests.agent_fakes import NOW, empty_ledger, features, make_deps


class ConstantPredictor:
    family = "fake"

    def __init__(self, value):
        self.value = value

    def predict(self, frame, positions):
        return np.full(len(positions), self.value)


def champions():
    return {c: Champion(ConstantPredictor(10.0), f"karachi_{c}", 3) for c in TARGET_COLUMNS}


def test_forecast_id_is_deterministic_unique_and_fits_a_bigint():
    origin = int(pd.Timestamp("2026-12-22 12:00", tz="UTC").timestamp())
    ids = {fa.forecast_id(origin, m, h) for m in TARGET_COLUMNS for h in range(24)}
    assert len(ids) == 8 * 24
    assert fa.forecast_id(origin, "aqi", 0) == fa.forecast_id(origin, "aqi", 0)
    assert min(ids) > 1 and max(ids) < 2**63
    later = fa.forecast_id(origin + 3600, "aqi", 0)
    assert later not in ids


def test_run_builds_192_ledger_rows_with_one_origin():
    deps = make_deps(load_champions=champions)
    out = fa.run({}, deps)
    rows = deps.log.rows["forecast_ledger"]
    assert len(rows) == 192 and len(out["forecast"]) == 192
    assert {r["origin_time_utc"] for r in rows} == {int(pd.Timestamp("2026-12-22 12:00", tz="UTC").timestamp())}
    assert sorted({r["horizon_hours"] for r in rows}) == list(range(1, 25))
    assert len({r["forecast_id"] for r in rows}) == 192
    logstore.to_frame("forecast_ledger", rows)  # the columns are the table's


def test_rerun_of_the_same_origin_adds_no_duplicates():
    first = make_deps(load_champions=champions)
    fa.run({}, first)
    ledger = pd.DataFrame(first.log.rows["forecast_ledger"])
    second = make_deps(load_champions=champions, read_ledger=lambda since: ledger)
    fa.run({}, second)
    assert second.log.rows["forecast_ledger"] == []


def test_stale_data_makes_no_forecast_and_logs_a_failure():
    deps = make_deps(read_features=lambda: features(newest="2026-12-22 05:00"),
                     load_champions=lambda: pytest.fail("must not load"))
    out = fa.run({}, deps)
    assert "forecast" not in out and "stale" in out["problems"][0]
    assert deps.log.rows["forecast_ledger"] == []
    assert deps.log.rows["agent_failure_log"][0]["error"] == "StaleDataError"


def test_wind_dir_error_is_circular():
    assert fa.absolute_error("wind_dir", 350.0, 10.0) == pytest.approx(20.0)
    assert fa.absolute_error("wind_dir", 10.0, 350.0) == pytest.approx(20.0)
    assert fa.absolute_error("aqi", 100.0, 130.0) == 30.0


def ledger_with(rows):
    base = dict(created_at=1, updated_at=1, origin_time_utc=0, horizon_hours=24,
                model_name="m", model_version=1, actual_value=None, abs_error=None)
    return pd.DataFrame([{**base, **row} for row in rows], columns=list(logstore.TABLES["forecast_ledger"].columns))


def observed(hour_value):
    times = [pd.Timestamp(t, tz="UTC") for t in hour_value]
    data = {c: [hour_value[t][c] if c in hour_value[t] else np.nan for t in hour_value] for c in TARGET_COLUMNS}
    return pd.DataFrame({"timestamp_utc": times, **data})


def test_actuals_are_filled_only_after_the_target_time():
    past = int(pd.Timestamp("2026-12-22 10:00", tz="UTC").timestamp())
    future = int(pd.Timestamp("2026-12-22 18:00", tz="UTC").timestamp())
    ledger = ledger_with([
        dict(forecast_id=10, target_time_utc=past, metric="wind_dir", value=10.0),
        dict(forecast_id=11, target_time_utc=future, metric="aqi", value=50.0),
    ])
    obs = observed({"2026-12-22 10:00": {"wind_dir": 350.0}, "2026-12-22 18:00": {"aqi": 60.0}})
    updates = fa.fill_actuals(ledger, obs, int(NOW.timestamp()))
    assert [u["forecast_id"] for u in updates] == [10]
    assert updates[0]["actual_value"] == 350.0 and updates[0]["abs_error"] == pytest.approx(20.0)
    assert updates[0]["created_at"] == 1 and updates[0]["updated_at"] == int(NOW.timestamp())


def test_rows_with_an_actual_or_without_an_observation_are_left_alone():
    past = int(pd.Timestamp("2026-12-22 10:00", tz="UTC").timestamp())
    ledger = ledger_with([
        dict(forecast_id=10, target_time_utc=past, metric="aqi", value=50.0, actual_value=55.0),
        dict(forecast_id=11, target_time_utc=past, metric="humidity_pct", value=50.0),
    ])
    obs = observed({"2026-12-22 10:00": {"aqi": 60.0}})
    assert fa.fill_actuals(ledger, obs, int(NOW.timestamp())) == []


def test_updates_and_new_rows_go_into_the_same_ledger_buffer():
    past = int(pd.Timestamp("2026-12-22 10:00", tz="UTC").timestamp())
    ledger = ledger_with([dict(forecast_id=10, target_time_utc=past, metric="aqi", value=50.0)])
    obs = observed({"2026-12-22 10:00": {"aqi": 60.0}})
    deps = make_deps(load_champions=champions, read_ledger=lambda since: ledger,
                     read_observations=lambda since: obs)
    out = fa.run({}, deps)
    rows = deps.log.rows["forecast_ledger"]
    assert len(rows) == 193 and rows[0]["forecast_id"] == 10 and rows[0]["actual_value"] == 60.0
    assert out["ledger"].loc[out["ledger"]["forecast_id"] == 10, "actual_value"].iloc[0] == 60.0
    logstore.to_frame("forecast_ledger", rows)


def test_a_failed_actuals_read_does_not_stop_the_forecast():
    past = int(pd.Timestamp("2026-12-22 10:00", tz="UTC").timestamp())
    ledger = ledger_with([dict(forecast_id=10, target_time_utc=past, metric="aqi", value=50.0)])

    def broken(since):
        raise ConnectionError

    deps = make_deps(load_champions=champions, read_ledger=lambda since: ledger,
                     read_observations=broken)
    out = fa.run({}, deps)
    assert len(out["forecast"]) == 192 and "actuals" in out["problems"][0]

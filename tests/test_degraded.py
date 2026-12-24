"""Degraded mode with fakes: choosing the source, a whole run, the writes."""

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("langgraph")  # only installed with the agents group

from agentweather import dashboard_data as data  # noqa: E402
from agentweather import ingest, logstore, store  # noqa: E402
from agentweather.agents import degraded  # noqa: E402
from agentweather.agents.graph import build_graph  # noqa: E402
from agentweather.config import TARGET_COLUMNS  # noqa: E402
from agentweather.forecast import Champion  # noqa: E402
from scripts import run_agents  # noqa: E402
from tests.agent_fakes import NOW, features, make_deps  # noqa: E402


NO_SLEEP = lambda seconds: None  # noqa: E731


class Constant:
    family = "fake"

    def predict(self, frame, positions):
        return np.full(len(positions), 10.0)


CHAMPIONS = {c: Champion(Constant(), f"karachi_{c}", 1) for c in TARGET_COLUMNS}


def source_frame(newest: pd.Timestamp = NOW + pd.Timedelta(hours=12)) -> pd.DataFrame:
    """What Open-Meteo returns: past days and some hours ahead."""
    times = pd.date_range(end=newest.floor("h"), periods=degraded.HISTORY_HOURS + 40, freq="h")
    step = np.arange(len(times))
    frame = pd.DataFrame({"timestamp_utc": times})
    for number, column in enumerate((*TARGET_COLUMNS, "pm2_5_ug_m3", "pm10_ug_m3")):
        frame[column] = (20 + number + 5 * np.sin(step / 7 + number)).round(1)
    return frame


def stale():
    return features("2026-12-20 20:00")


def choose(read_stored, off=False, fetcher=source_frame):
    return degraded.choose_source(read_stored, NOW, off=off, fetcher=fetcher, sleep=NO_SLEEP)


def test_the_switch_is_read_from_the_variable():
    assert degraded.writes_off({"FEATURE_STORE_WRITES": " OFF "})
    assert not degraded.writes_off({"FEATURE_STORE_WRITES": ""})
    assert not degraded.writes_off({})


def test_fresh_stored_features_are_used_as_they_are():
    source = choose(features, fetcher=lambda: pytest.fail("Open-Meteo must not be called"))
    assert not source.degraded and source.observations is None


def test_writes_off_makes_a_run_degraded_even_with_fresh_features():
    source = choose(features, off=True)
    assert source.degraded and source.writes_off and source.observations is None


def test_old_stored_features_are_replaced_by_features_built_in_memory():
    source = choose(stale)
    assert source.reasons == ["newest stored feature row is 2026-12-20 20:00 UTC"]
    assert source.features["timestamp_utc"].max() == NOW.floor("h")
    assert len(source.features) == degraded.HISTORY_HOURS - degraded.WARMUP_HOURS


@pytest.mark.parametrize("fetcher", [
    lambda: pd.DataFrame(),  # Open-Meteo fails
    lambda: source_frame(NOW - pd.Timedelta(hours=7)),  # its newest hour is too old
])
def test_without_usable_open_meteo_data_the_forecast_is_still_refused(fetcher):
    source = choose(stale, fetcher=fetcher)
    deps = degraded.adapt(make_deps(read_features=lambda: source.features,
                                    load_champions=lambda: CHAMPIONS), source)
    final = build_graph(deps, {"drift": degraded.drift_run}).invoke(
        {"run_id": "r", "started_at": 0, "problems": []})
    assert "forecast" not in final and "stale data" in final["problems"][0]
    assert not run_agents.succeeded(final)


def whole_degraded_run():
    source = choose(stale)
    deps = degraded.adapt(make_deps(read_features=lambda: source.features,
                                    load_champions=lambda: CHAMPIONS), source)
    final = build_graph(deps, {"drift": degraded.drift_run}).invoke(
        {"run_id": "r", "started_at": 0, "problems": []})
    return source, deps, final


def test_a_whole_degraded_run_forecasts_and_skips_model_drift():
    source, deps, final = whole_degraded_run()
    assert final["problems"] == [] and run_agents.succeeded(final)
    assert final["train_needed"] is False and len(final["forecast"]) == 192
    drift = pd.DataFrame(deps.log.rows["drift_log"])
    model = drift.loc[drift["kind"] == "model_error_ratio"]
    assert len(model) == len(TARGET_COLUMNS) and model["statistic"].isna().all()
    assert set(model["action"]) == {"skipped: degraded mode"}
    assert data.not_enough_data(model).all()
    assert drift.loc[drift["kind"] == "data_psi", "statistic"].notna().all()


def test_the_results_are_saved_as_dashboard_tables(tmp_path):
    source, deps, final = whole_degraded_run()
    degraded.save_for_dashboard(tmp_path, deps.log.rows, final["forecast"], source, NOW)
    saved = {path.stem for path in tmp_path.glob("*.csv")}
    assert {"forecast", "observations", "weather_report", "drift_events"} <= saved
    for name in saved:
        frame = data.parse_csv((tmp_path / f"{name}.csv").read_text(encoding="utf-8"), name)
        assert len(frame) and "missing" not in frame.attrs, name
    assert "newest stored feature row" in (tmp_path / degraded.INFO_FILE).read_text()


def test_actuals_are_read_from_memory():
    source = choose(stale)
    deps = degraded.adapt(make_deps(), source)
    since = int((NOW - pd.Timedelta(hours=5)).timestamp())
    assert len(deps.read_observations(since)) == 5


def test_an_unreadable_ledger_does_not_stop_a_degraded_run():
    def broken(since):
        raise ConnectionError

    deps = degraded.adapt(make_deps(read_ledger=broken), choose(stale))
    assert deps.read_ledger(0).empty


ROW = {"event_id": 1, "created_at": 100, "metric": "aqi", "level": "info"}


@pytest.fixture
def fake_group(monkeypatch, tmp_path):
    executions = []
    group = SimpleNamespace(
        features=[], materialization_job=SimpleNamespace(get_executions=lambda: executions))
    monkeypatch.setattr(logstore, "open_group", lambda name, feature_store=None: group)
    monkeypatch.setattr(logstore, "UNSENT_DIR", tmp_path)
    monkeypatch.setattr(ingest.time, "sleep", lambda seconds: pytest.fail("no waiting"))
    return executions


def test_a_failed_write_is_tried_once_and_the_rows_are_kept(monkeypatch, fake_group, tmp_path):
    attempts = []

    def refuse(group, frame):
        attempts.append(1)
        raise RuntimeError("quota")

    monkeypatch.setattr(store, "upsert_rows", refuse)
    assert degraded.write_once("alert_log", [ROW], None) is False
    assert len(attempts) == 1
    kept = pd.read_csv(tmp_path / "alert_log_unsent.csv")
    assert list(kept.columns) == list(logstore.TABLES["alert_log"].columns)
    assert kept["event_id"].tolist() == [1]


def test_a_write_that_works_keeps_nothing(monkeypatch, fake_group, tmp_path):
    monkeypatch.setattr(store, "upsert_rows", lambda group, frame: None)
    assert degraded.write_once("alert_log", [ROW], None) is True
    assert not list(tmp_path.iterdir())


def test_nothing_is_sent_while_a_job_is_unfinished(monkeypatch, fake_group, tmp_path):
    fake_group.append(SimpleNamespace(final_status="UNDEFINED"))
    monkeypatch.setattr(store, "upsert_rows", lambda group, frame: pytest.fail("sent"))
    assert degraded.write_once("alert_log", [ROW], None) is False
    assert (tmp_path / "alert_log_unsent.csv").exists()


def test_writes_off_only_keeps_the_rows(monkeypatch, fake_group, tmp_path):
    monkeypatch.setattr(store, "upsert_rows", lambda group, frame: pytest.fail("sent"))
    assert degraded.keep_only("alert_log", [ROW]) is False
    assert (tmp_path / "alert_log_unsent.csv").exists()


class FakeLive:
    def __init__(self, source):
        self.source = source

    def build(self, log, use_llm):
        deps = make_deps(log=log, read_features=lambda: self.source.features,
                         load_champions=lambda: CHAMPIONS)
        return degraded.adapt(deps, self.source), lambda name, rows: False, self.source


@pytest.mark.parametrize("off", [False, True])
def test_a_degraded_run_exits_zero_although_writes_fail(monkeypatch, tmp_path, capsys, off):
    monkeypatch.setattr(run_agents, "live", FakeLive(choose(stale, off=off)))
    monkeypatch.setattr(run_agents.sys, "argv", ["run_agents.py"])
    monkeypatch.setattr(logstore, "UNSENT_DIR", tmp_path)
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary.md"))
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "output.txt"))
    assert run_agents.main() == 0
    out = capsys.readouterr().out
    assert "::warning title=Degraded mode::" in out and "::error::" not in out
    summary = (tmp_path / "summary.md").read_text()
    assert "DEGRADED MODE" in summary and "forecast_ledger" in summary
    assert ("FEATURE_STORE_WRITES=off" in summary) == off
    assert (tmp_path / "degraded" / "forecast.csv").exists()

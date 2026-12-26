"""Every dashboard page run with Streamlit's AppTest, on both backends."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

pytest.importorskip("streamlit")
pytest.importorskip("plotly")
from streamlit.testing.v1 import AppTest  # noqa: E402

from agentweather import dashboard_data as data  # noqa: E402


APP = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP))
PAGES = sorted(path.name for path in (APP / "pages").glob("*.py"))
# What each page must show on the sample backend.
EXPECTED = {
    "1_Forecast.py": "Past forecasts against what happened",
    "2_Weather_report.py": "SAMPLE REPORT",
    "3_Agent_activity.py": "Latest agent calls",
    "4_EDA.py": None,
    "5_Model_performance.py": None,
    "6_Explainability.py": "SHAP and LIME show how",
    "7_Drift.py": "Newest check",
}


class FakeGroup:
    def __init__(self, frame):
        self.frame = frame

    def select(self, columns):
        return FakeGroup(self.frame[columns])

    def read(self, dataframe_type):
        return self.frame.copy()


def use_project(monkeypatch, groups):
    store = SimpleNamespace(get_feature_group=lambda name, version: (
        FakeGroup(groups[name]) if name in groups else None))
    registry = SimpleNamespace(get_models=lambda name: [])
    project = SimpleNamespace(get_feature_store=lambda: store, get_model_registry=lambda: registry)
    monkeypatch.setattr(data, "_project", lambda: project)


def stored(name, **changes):
    """A sample frame as the Feature Store would hold it (the group name is the key)."""
    frame = data.sample_frame(name)
    for column in frame.columns:
        if pd.api.types.is_datetime64_any_dtype(frame[column]):
            frame[column] = frame[column].astype("int64") // 10**9
    return frame.assign(**changes)


@pytest.fixture(autouse=True)
def fresh_cache():
    import streamlit as st

    st.cache_data.clear()
    yield
    st.cache_data.clear()


def run(page, monkeypatch, backend):
    import streamlit as st

    # The pages cache what they load, and each call here is a new scenario.
    st.cache_data.clear()
    monkeypatch.setenv(data.BACKEND_VARIABLE, backend)
    test = AppTest.from_file(str(APP / "pages" / page), default_timeout=60)
    return test.run()


def text(test):
    parts = [item.value for group in (test.markdown, test.caption, test.info, test.warning, test.error, test.subheader)
             for item in group]
    return "\n".join(str(part) for part in parts)


@pytest.mark.parametrize("page", PAGES)
def test_every_page_runs_on_the_sample_backend(page, monkeypatch):
    test = run(page, monkeypatch, data.SAMPLE)
    assert not test.exception, test.exception
    assert not test.error
    # The EDA page shows fixed files and loads no data.
    assert page == "4_EDA.py" or any("SAMPLE DATA" in item.value for item in test.warning)
    if EXPECTED[page]:
        assert EXPECTED[page] in text(test)


@pytest.mark.parametrize("page", PAGES)
def test_every_page_runs_on_an_empty_feature_store(page, monkeypatch):
    use_project(monkeypatch, {})
    test = run(page, monkeypatch, data.FEATURE_STORE)
    assert not test.exception, test.exception
    assert not any("SAMPLE DATA" in item.value for item in test.warning)


def filled_store(monkeypatch, **overrides):
    groups = {
        "forecast_ledger": stored("forecast_history").assign(forecast_id=range(384), created_at=5),
        "karachi_observations": stored("observations"),
        "weather_report_log": stored("weather_report"),
        "alert_log": stored("alerts"),
        "agent_call_log": stored("agent_calls"),
        "agent_failure_log": stored("failed_calls"),
        "drift_log": stored("drift_events"),
        "explanations": stored("explanations"),
    }
    groups.update(overrides)
    use_project(monkeypatch, groups)


@pytest.mark.parametrize("page", [p for p in PAGES if p not in ("4_EDA.py", "5_Model_performance.py")])
def test_pages_run_on_the_feature_store_backend_with_rows(page, monkeypatch):
    filled_store(monkeypatch)
    test = run(page, monkeypatch, data.FEATURE_STORE)
    assert not test.exception, test.exception
    assert not test.error
    assert not any("SAMPLE DATA" in item.value for item in test.warning)


def test_an_old_forecast_gets_a_warning_not_an_error(monkeypatch):
    old = pd.Timestamp.now(tz="UTC") - pd.Timedelta(hours=12)
    report = stored("weather_report").assign(forecast_origin_time=int(old.timestamp()))
    filled_store(monkeypatch, weather_report_log=report)
    test = run("2_Weather_report.py", monkeypatch, data.FEATURE_STORE)
    assert not test.error
    assert any("12 hours old" in item.value for item in test.warning)
    assert "12 hours ago" in text(test)

    fresh = report.assign(forecast_origin_time=int((pd.Timestamp.now(tz="UTC") - pd.Timedelta(hours=2)).timestamp()))
    filled_store(monkeypatch, weather_report_log=fresh)
    test = run("2_Weather_report.py", monkeypatch, data.FEATURE_STORE)
    assert not any("hours old" in item.value for item in test.warning)


def test_forecast_page_shows_origin_age_and_the_old_warning(monkeypatch):
    test = run("1_Forecast.py", monkeypatch, data.SAMPLE)
    assert "ago)." in text(test)
    assert not any("hours old" in item.value for item in test.warning)

    old = stored("forecast").assign(
        origin_time_utc=int((pd.Timestamp.now(tz="UTC") - pd.Timedelta(hours=9)).timestamp()))
    filled_store(monkeypatch, forecast_ledger=old.assign(forecast_id=range(len(old)), created_at=5))
    test = run("1_Forecast.py", monkeypatch, data.FEATURE_STORE)
    assert any("9 hours old" in item.value for item in test.warning)
    assert not test.error


def test_forecast_page_says_when_there_are_too_few_actuals(monkeypatch):
    few = stored("forecast_history").assign(forecast_id=range(384), created_at=5)
    few.loc[few["target_time_utc"] < few["target_time_utc"].max() - 2 * 3600, "actual_value"] = float("nan")
    filled_store(monkeypatch, forecast_ledger=few)
    test = run("1_Forecast.py", monkeypatch, data.FEATURE_STORE)
    assert any("Not enough actuals yet" in item.value for item in test.info)
    assert not test.selectbox


def test_forecast_page_with_no_actuals_at_all(monkeypatch):
    none = stored("forecast_history").assign(forecast_id=range(384), created_at=5, actual_value=float("nan"))
    filled_store(monkeypatch, forecast_ledger=none)
    test = run("1_Forecast.py", monkeypatch, data.FEATURE_STORE)
    assert any("no forecast has an actual value" in item.value for item in test.info)


def test_explainability_shows_fit_beside_lime_and_flags_a_low_fit(monkeypatch):
    test = run("6_Explainability.py", monkeypatch, data.SAMPLE)
    assert [m.label for m in test.metric] == ["Fit (R squared)"]
    assert not test.warning[1:]
    test.selectbox[0].select("precip_mm").run()
    assert not test.exception
    body = text(test)
    assert "chance of rain, not the millimetres" in body
    assert "Precipitation has two SHAP charts" in body
    assert any("Low fit" in item.value for item in test.warning)
    assert len(test.get("plotly_chart")) == 3
    test.selectbox[0].select("wind_dir").run()
    assert "sin/cos" in text(test) and len(test.get("plotly_chart")) == 3
    assert "only for aqi and wind_dir" in text(test)
    assert test.slider[0].value == 15


def test_one_unit_per_chart_on_the_explainability_page(monkeypatch):
    mixed = stored("explanations")
    mixed.loc[(mixed["metric"] == "aqi") & (mixed["method"] == "shap") & (mixed["rank"] > 10), "unit"] = "mm"
    filled_store(monkeypatch, explanations=mixed)
    test = run("6_Explainability.py", monkeypatch, data.FEATURE_STORE)
    assert not test.exception
    # aqi has shap in two units and lime in one: three charts, never two units in one.
    assert len(test.get("plotly_chart")) == 3


def test_drift_page_shows_threshold_triggered_and_the_not_enough_data_note(monkeypatch):
    test = run("7_Drift.py", monkeypatch, data.SAMPLE)
    assert not test.exception
    tables = [item.value for item in test.dataframe]
    assert len(tables) == 3 + 0 or len(tables) >= 3
    first = tables[0]
    assert list(first.columns) == ["Metric", "Statistic", "Threshold", "Triggered", "Action"]
    # With nothing done in a table, the Action column is left out.
    assert "Action" not in tables[1].columns
    assert first["Threshold"].tolist() == [3.853] and first["Triggered"].tolist() == ["yes"]
    model = tables[2]
    assert model["Triggered"].tolist() == ["not checked"]
    body = text(test)
    assert "Not enough data" in body and "24 hours with actuals" in body
    assert "skipped on purpose" in body
    assert test.metric[0].value == "1" and test.metric[2].value == "1"


def test_agent_activity_shows_provider_and_model(monkeypatch):
    test = run("3_Agent_activity.py", monkeypatch, data.SAMPLE)
    columns = [list(item.value.columns) for item in test.dataframe]
    assert any({"provider", "model"} <= set(c) for c in columns)
    assert all("provider" in c and "model" in c for c in columns if "agent" in c)


@pytest.mark.parametrize("page", PAGES)
def test_every_page_says_when_the_snapshot_was_exported(page, monkeypatch, tmp_path):
    old = pd.Timestamp.now(tz="UTC") - pd.Timedelta(hours=10)
    (tmp_path / data.MANIFEST).write_text(f'{{"exported_at": "{old.isoformat()}"}}', encoding="utf-8")
    for name in data.COLUMNS:
        data.sample_frame(name).to_csv(tmp_path / f"{name}.csv", index=False)
    monkeypatch.setenv(data.SNAPSHOT_VARIABLE, str(tmp_path))
    test = run(page, monkeypatch, data.SNAPSHOT)
    assert not test.exception, test.exception
    assert not test.error
    assert not any("SAMPLE DATA" in item.value for item in test.warning)
    assert "Data exported at" in text(test) and "10 hours ago" in text(test)
    assert any("This data is 10 hours old" in item.value for item in test.warning)


def test_a_snapshot_that_cannot_be_fetched_is_an_error(monkeypatch, tmp_path):
    monkeypatch.setenv(data.SNAPSHOT_VARIABLE, str(tmp_path))
    test = run("7_Drift.py", monkeypatch, data.SNAPSHOT)
    assert not test.exception
    errors = [item.value for item in test.error]
    assert any("could not fetch drift_events.csv" in value for value in errors)
    assert not any("No data yet" in item.value for item in test.info)


BANNER = ("Degraded mode: forecasts computed outside the Feature Store because Hopsworks "
          "free-tier compute is exhausted.")


@pytest.mark.parametrize("page", PAGES)
@pytest.mark.parametrize("degraded", [True, False])
def test_the_degraded_banner_follows_the_manifest(page, degraded, monkeypatch, tmp_path):
    manifest = {"exported_at": pd.Timestamp.now(tz="UTC").isoformat()}
    if degraded:
        manifest["degraded"] = {"generated_at": "2026-12-24T15:30:00+00:00", "reasons": ["test"]}
    (tmp_path / data.MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")
    for name in data.COLUMNS:
        data.sample_frame(name).to_csv(tmp_path / f"{name}.csv", index=False)
    monkeypatch.setenv(data.SNAPSHOT_VARIABLE, str(tmp_path))
    test = run(page, monkeypatch, data.SNAPSHOT)
    assert not test.exception, test.exception
    banners = [item.value for item in test.warning if item.value.startswith(BANNER)]
    assert len(banners) == (1 if degraded else 0)
    if degraded:
        assert banners[0].endswith("Generated 24 Dec 2026 20:30 Karachi time.")

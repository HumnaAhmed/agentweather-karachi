import subprocess
import sys
from types import SimpleNamespace

import pandas as pd
import pytest

from agentweather import dashboard_data as data
from agentweather.config import TARGET_COLUMNS


NOW = pd.Timestamp("2026-12-20 12:00", tz="UTC")
LOADERS = {
    "forecast": data.load_forecast,
    "observations": data.load_recent_observations,
    "alerts": data.load_alerts,
    "weather_report": data.load_weather_report,
    "agent_calls": data.load_agent_calls,
    "failed_calls": data.load_failed_calls,
    "drift_events": data.load_drift_events,
    "model_table": data.load_model_table,
}


class FakeGroup:
    def __init__(self, frame):
        self.frame = frame

    def select(self, columns):
        return FakeGroup(self.frame[columns])

    def read(self, dataframe_type):
        return self.frame.copy()


def use_fake_project(monkeypatch, groups=None, models=None):
    groups = groups or {}
    store = SimpleNamespace(
        get_feature_group=lambda name, version: (
            FakeGroup(groups[name]) if name in groups else None
        )
    )
    registry = SimpleNamespace(get_models=lambda name: (models or {}).get(name, []))
    project = SimpleNamespace(
        get_feature_store=lambda: store, get_model_registry=lambda: registry
    )
    monkeypatch.setattr(data, "_project", lambda: project)


def ledger(origin, value):
    return pd.DataFrame(
        {
            "target_time_utc": [origin + pd.Timedelta(hours=24)],
            "metric": ["aqi"],
            "value": [value],
            "model_name": ["karachi_aqi"],
            "model_version": [1],
            "origin_time_utc": [origin],
        }
    )


@pytest.mark.parametrize(
    "value, expected",
    [
        (0, "Good"), (50, "Good"), (50.4, "Good"), (50.5, "Moderate"),
        (51, "Moderate"), (100, "Moderate"),
        (101, "Unhealthy for Sensitive Groups"),
        (150, "Unhealthy for Sensitive Groups"), (151, "Unhealthy"),
        (200, "Unhealthy"), (201, "Very Unhealthy"), (300, "Very Unhealthy"),
        (301, "Hazardous"), (500, "Hazardous"), (-1, None), (float("nan"), None),
    ],
)
def test_aqi_band_edges(value, expected):
    assert data.aqi_category(value) == expected


@pytest.mark.parametrize(
    "value, expected",
    [
        (0, "Low"), (2.4, "Low"), (2.5, "Moderate"), (5, "Moderate"), (6, "High"),
        (7, "High"), (8, "Very High"), (10, "Very High"), (11, "Extreme"), (None, None),
    ],
)
def test_uv_band_edges(value, expected):
    assert data.uv_category(value) == expected


@pytest.mark.parametrize(
    "degrees, expected",
    [(0, "N"), (11.2, "N"), (11.25, "NNE"), (90, "E"), (247.5, "WSW"),
     (348.75, "N"), (360, "N"), (-90, "W"), (float("nan"), None)],
)
def test_compass_name(degrees, expected):
    assert data.compass_name(degrees) == expected


def test_circular_mean_wraps_around_north():
    mean = data.circular_mean(pd.Series([350.0, 10.0]))
    assert min(mean, 360 - mean) == pytest.approx(0, abs=1e-9)
    assert data.circular_mean(pd.Series([0.0, 180.0])) is None
    assert data.circular_mean(pd.Series([], dtype=float)) is None


def test_arrow_points_away_from_the_source():
    assert data.arrow_angle(270) == 90
    assert data.arrow_angle(0) == 180


@pytest.mark.parametrize(
    "amount, chance, expected",
    [
        (0.0, 5, "No rain expected"),
        (0.0, 20, "Small chance of rain"),
        (0.05, 50, "Rain possible"),
        (0.1, 30, "Chance of light rain"),
        (2.5, 80, "Moderate rain likely"),
        (7.6, 90, "Heavy rain likely"),
        (1.0, None, "Light rain likely"),
        (None, None, "No rain data"),
    ],
)
def test_rain_wording(amount, chance, expected):
    assert data.rain_wording(amount, chance) == expected


def test_local_time_is_five_hours_ahead():
    assert data.to_local("2026-12-20 20:30").strftime("%d %H:%M") == "21 01:30"
    series = data.to_local(pd.Series([NOW]))
    assert series.dt.hour.tolist() == [17]


def test_staleness():
    times = pd.Series([NOW - pd.Timedelta(hours=10), NOW - pd.Timedelta(hours=4)])
    assert data.age_hours(times, NOW) == 4
    assert data.is_stale(4) and not data.is_stale(3)
    assert data.age_hours(pd.Series([], dtype="datetime64[ns, UTC]"), NOW) is None
    assert not data.is_stale(None)


def test_sample_data_only_when_asked_for(monkeypatch):
    assert data.requested_backend({}) == data.FEATURE_STORE
    assert data.requested_backend({"DASHBOARD_ALLOW_SAMPLE": "1"}) == data.FEATURE_STORE
    assert data.requested_backend({data.BACKEND_VARIABLE: "sample"}) == data.SAMPLE
    with pytest.raises(ValueError):
        data.requested_backend({data.BACKEND_VARIABLE: "other"})

    # An empty or unreadable Feature Store stays empty.
    monkeypatch.delenv(data.BACKEND_VARIABLE, raising=False)
    monkeypatch.setenv("DASHBOARD_ALLOW_SAMPLE", "1")
    use_fake_project(monkeypatch)
    frame = data.load_forecast()
    assert frame.empty and frame.attrs["source"] == data.FEATURE_STORE


@pytest.mark.parametrize("name", LOADERS)
def test_missing_groups_give_empty_frames_with_the_columns(monkeypatch, name):
    use_fake_project(monkeypatch)
    frame = LOADERS[name](backend=data.FEATURE_STORE)
    assert frame.empty
    assert list(frame.columns) == data.COLUMNS[name]
    assert "problem" not in frame.attrs


@pytest.mark.parametrize("name", LOADERS)
def test_read_errors_do_not_crash_or_fall_back(monkeypatch, name):
    def fail():
        raise ConnectionError("host and project details")

    monkeypatch.setattr(data, "_project", fail)
    frame = LOADERS[name](backend=data.FEATURE_STORE)
    assert frame.empty
    assert list(frame.columns) == data.COLUMNS[name]
    assert frame.attrs == {"source": data.FEATURE_STORE, "problem": "ConnectionError"}


@pytest.mark.parametrize("name", LOADERS)
def test_sample_frames_have_rows_and_the_columns(name):
    frame = LOADERS[name](backend=data.SAMPLE)
    assert not frame.empty
    assert list(frame.columns) == data.COLUMNS[name]
    assert frame.attrs == {"source": data.SAMPLE}


def test_sample_forecast_covers_24_hours_of_every_metric():
    frame = data.load_forecast(backend=data.SAMPLE)
    assert frame.groupby("metric").size().to_dict() == dict.fromkeys(TARGET_COLUMNS, 24)


def test_only_the_newest_forecast_is_kept(monkeypatch):
    older = ledger(NOW - pd.Timedelta(hours=1), 70.0)
    newest = pd.concat([ledger(NOW, 80.0), ledger(NOW, 90.0)])
    use_fake_project(monkeypatch, {"forecast_ledger": pd.concat([newest, older])})
    assert data.load_forecast(backend=data.FEATURE_STORE)["value"].tolist() == [90.0]


def test_stored_epoch_times_and_missing_columns(monkeypatch):
    table = pd.DataFrame({"ts_epoch": [int(NOW.timestamp())], "kind": ["psi"]})
    use_fake_project(monkeypatch, {"drift_log": table})
    frame = data.load_drift_events(backend=data.FEATURE_STORE)
    assert frame["created_at"].iloc[0] == NOW
    assert frame.attrs["missing"] == ["metric", "statistic", "threshold", "action"]


def test_recent_observations_count_back_from_the_newest_row(monkeypatch):
    times = pd.date_range("2026-01-01", periods=10, freq="h", tz="UTC")
    table = pd.DataFrame({"timestamp_utc": times[::-1], **dict.fromkeys(TARGET_COLUMNS, 1.0)})
    use_fake_project(monkeypatch, {"karachi_observations": table})
    frame = data.load_recent_observations(3, backend=data.FEATURE_STORE)
    assert frame["timestamp_utc"].tolist() == list(times[-3:])


def test_model_table_uses_the_newest_registered_version(monkeypatch):
    def model(version, rmse):
        return SimpleNamespace(
            version=version,
            description="24 hour forecast of aqi, family ridge",
            training_metrics={"rmse": rmse, "mae": 1.0, "baseline_rmse": 9.0},
        )

    use_fake_project(monkeypatch, models={"karachi_aqi": [model(2, 5.0), model(1, 7.0)]})
    frame = data.load_model_table(backend=data.FEATURE_STORE)
    assert frame[["target", "model_version", "family", "rmse"]].values.tolist() == [
        ["aqi", 2, "ridge", 5.0]
    ]
    assert pd.isna(frame["r2"].iloc[0])


def attempts(*rows):
    """(created_at, status, fallback_level) rows of the call log."""
    table = pd.DataFrame(rows, columns=["created_at", "status", "fallback_level"])
    return data.conform(table, "agent_calls", data.SAMPLE)


def as_failures(calls):
    """What the failure log holds: every row that is not a success."""
    table = calls.loc[calls["status"] != "success"]
    return data.conform(table, "failed_calls", data.SAMPLE)


def test_failed_attempts_are_not_fallbacks():
    at = "2026-12-20T08:00:00Z"
    calls = attempts(
        # One call answered at once, one by model B, one by the template.
        (at, "success", 0),
        (at, "failed", 0), (at, "success", 1),
        (at, "failed", 0), (at, "failed", 1), (at, "fallback_template", 3),
    )
    failures = as_failures(calls)
    assert data.call_counts(calls, failures, NOW) == {
        "calls": 3, "failed_attempts": 3, "fallbacks": 2, "fallback_share": 2 / 3,
    }
    shown = data.failed_or_fallback(calls, failures)
    assert shown["outcome"].value_counts().to_dict() == {"failed": 3, "fallback": 2}


def test_call_counts_use_the_karachi_day():
    calls = attempts(
        # 19:30 UTC on the 19th is already the 20th in Karachi.
        ("2026-12-19T19:30:00Z", "success", 1),
        ("2026-12-20T08:00:00Z", "success", 0),
        ("2026-12-19T18:00:00Z", "success", 1),
    )
    failures = as_failures(calls)
    counts = data.call_counts(calls, failures, NOW)
    assert (counts["calls"], counts["fallback_share"]) == (2, 0.5)
    assert data.call_counts(calls.iloc[:0], failures, NOW)["fallback_share"] is None
    assert data.failed_or_fallback(calls.iloc[:0], failures).empty


def test_the_test_row_is_left_out(monkeypatch):
    table = pd.DataFrame(
        {
            "event_id": [1, 2],
            "created_at": [946684800, int(NOW.timestamp())],
            "kind": ["TEST ROW, not real data", "data"],
        }
    )
    use_fake_project(monkeypatch, {"drift_log": table})
    frame = data.load_drift_events(backend=data.FEATURE_STORE)
    assert frame["kind"].tolist() == ["data"]

    use_fake_project(monkeypatch, {"drift_log": table.head(1)})
    frame = data.load_drift_events(backend=data.FEATURE_STORE)
    assert frame.empty and list(frame.columns) == data.COLUMNS["drift_events"]
    assert frame.attrs == {"source": data.FEATURE_STORE}


def test_current_alerts_drop_old_ones():
    alerts = pd.DataFrame({"created_at": [NOW - pd.Timedelta(hours=1), NOW - pd.Timedelta(days=2)]})
    assert len(data.current_alerts(alerts, NOW)) == 1


def test_eda_grouping_and_sections(tmp_path):
    for name in ("precip_mm_daily.png", "precip_prob_daily.png", "correlation_heatmap.png"):
        (tmp_path / name).write_bytes(b"x")
    groups = data.eda_figures(tmp_path)
    assert list(groups) == ["precip_mm", "precip_prob", data.EDA_OTHER]
    text = "# Title\nintro\n## aqi\n\n- one\n## Across metrics\n- two\n"
    assert data.eda_sections(text) == {"aqi": "- one", "across metrics": "- two"}


def test_module_needs_no_streamlit_or_plotly():
    code = (
        "import sys, agentweather.dashboard_data; "
        "print(sorted({'streamlit', 'plotly'} & set(sys.modules)))"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert done.stdout.strip() == "[]"


def test_forecast_table_has_words_and_local_time():
    forecast = data.conform(
        pd.DataFrame(
            {
                "target_time_utc": [NOW] * 3,
                "metric": ["aqi", "wind_dir", "precip_prob"],
                "value": [151.0, 270.0, 30.0],
            }
        ),
        "forecast",
        data.SAMPLE,
    )
    row = data.forecast_table(forecast).iloc[0]
    assert row["local_time"] == "Sun 20 Dec 17:00"
    assert (row["aqi_category"], row["wind_from"]) == ("Unhealthy", "W")
    assert row["rain"] == "Small chance of rain"
    assert pd.isna(row["uv_category"]) and pd.isna(row["temperature_c"])


def test_rmse_improvement_skips_a_zero_baseline():
    table = pd.DataFrame(
        {"target": ["aqi", "precip_mm"], "rmse": [8.0, 0.1], "baseline_rmse": [10.0, 0.0]}
    )
    assert data.rmse_improvement(table).round(6).to_dict() == {"aqi": 20.0}


def test_a_read_that_fails_once_is_tried_again(monkeypatch):
    use_fake_project(monkeypatch, {"forecast_ledger": ledger(NOW, 80.0)})
    working = data._project
    attempts = []

    def flaky():
        attempts.append(1)
        if len(attempts) == 1:
            raise TimeoutError
        return working()

    monkeypatch.setattr(data, "_project", flaky)
    frame = data.load_forecast(backend=data.FEATURE_STORE)
    assert len(frame) == 1 and "problem" not in frame.attrs

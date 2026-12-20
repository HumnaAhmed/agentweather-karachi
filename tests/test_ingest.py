import json
import warnings
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
import requests
from hopsworks_common.job import Job
from hopsworks.client.exceptions import JobExecutionException, RestAPIError

from agentweather.config import TARGET_COLUMNS
from agentweather.ingest import (
    SKIPPED_WARNING,
    IngestionError,
    main,
    prepare_ingestion_batch,
    run_ingestion,
)
from agentweather.sources import open_meteo
from agentweather.sources._common import TIME_COLUMN, empty_frame


FIXTURES = Path(__file__).parent / "fixtures"


def execution(final_status, execution_id=7):
    state = "RUNNING" if final_status == "UNDEFINED" else "FINISHED"
    return SimpleNamespace(id=execution_id, state=state, final_status=final_status)


class FakeJob:
    """Report each listed final status once, then keep reporting the last one."""

    def __init__(self, *final_statuses):
        self.final_statuses = list(final_statuses)
        self.lookups = 0

    def get_executions(self):
        status = self.final_statuses[min(self.lookups, len(self.final_statuses) - 1)]
        self.lookups += 1
        return [execution(status)]


class FakeFeatureGroup:
    features = []

    def __init__(self):
        self.rows = {}
        self.materialization_job = FakeJob("SUCCEEDED")

    def insert(self, frame, **options):
        assert options == {"operation": "upsert", "wait": True}
        for row in frame.to_dict("records"):
            self.rows[row[TIME_COLUMN]] = row


def fixture_history(monkeypatch, now):
    weather = json.loads(
        (FIXTURES / "open_meteo_weather.json").read_text(encoding="utf-8")
    )
    air_quality = json.loads(
        (FIXTURES / "open_meteo_air_quality.json").read_text(encoding="utf-8")
    )

    def fake_get_json(source, url, params):
        return weather if url == open_meteo.WEATHER_URL else air_quality

    monkeypatch.setattr(open_meteo, "get_json", fake_get_json)
    sample = open_meteo.fetch_open_meteo_recent()
    history = pd.concat([sample] * 36, ignore_index=True)
    history[TIME_COLUMN] = pd.date_range(end=now, periods=72, freq="h")
    history["precip_mm"] = 0.0
    return history


def test_clean_current_hour_is_kept_and_forecast_targets_are_empty(monkeypatch):
    now = pd.Timestamp("2026-12-12T12:00:00Z")
    source = fixture_history(monkeypatch, now)
    observation_group = FakeFeatureGroup()
    feature_group = FakeFeatureGroup()

    run_ingestion(
        fetcher=lambda: source,
        feature_groups=(observation_group, feature_group),
        now=now,
        sleep=lambda _: None,
    )

    assert len(observation_group.rows) == 48
    assert len(feature_group.rows) == 48
    assert now in observation_group.rows
    assert feature_group.rows[now]["is_forecast_row"]
    assert all(
        pd.isna(feature_group.rows[now][f"target_{column}"])
        for column in TARGET_COLUMNS
    )
    assert not feature_group.rows[now - pd.Timedelta(hours=24)]["is_forecast_row"]


def test_missing_hour_is_filled_by_the_documented_imputation(monkeypatch):
    now = pd.Timestamp("2026-12-12T12:00:00Z")
    source = fixture_history(monkeypatch, now).drop(index=62)

    observations, _, _ = prepare_ingestion_batch(source, now)

    missing_hour = now - pd.Timedelta(hours=9)
    row = observations.loc[observations[TIME_COLUMN] == missing_hour].iloc[0]
    assert row["temperature_c_imputed"]
    assert pd.notna(row["temperature_c"])


def test_second_run_upserts_existing_hours_without_duplicates(monkeypatch):
    now = pd.Timestamp("2026-12-12T12:00:00Z")
    source = fixture_history(monkeypatch, now)
    changed_source = source.copy()
    changed_hour = now - pd.Timedelta(hours=10)
    changed_source.loc[
        changed_source[TIME_COLUMN] == changed_hour,
        "temperature_c",
    ] += 5
    observation_group = FakeFeatureGroup()
    feature_group = FakeFeatureGroup()
    groups = (observation_group, feature_group)

    run_ingestion(
        fetcher=lambda: source,
        feature_groups=groups,
        now=now,
        sleep=lambda _: None,
    )
    original_value = observation_group.rows[changed_hour]["temperature_c"]
    run_ingestion(
        fetcher=lambda: changed_source,
        feature_groups=groups,
        now=now,
        sleep=lambda _: None,
    )

    assert len(observation_group.rows) == 48
    assert len(feature_group.rows) == 48
    assert observation_group.rows[changed_hour]["temperature_c"] == original_value + 5


def test_source_failure_retries_then_returns_nonzero(caplog):
    calls = []

    def failed_source():
        calls.append(True)
        return empty_frame()

    result = main(
        fetcher=failed_source,
        feature_groups=(FakeFeatureGroup(), FakeFeatureGroup()),
        now=pd.Timestamp("2026-12-12T12:00:00Z"),
        sleep=lambda _: None,
    )

    assert result == 1
    assert len(calls) == 2
    assert "Open-Meteo source failed after 2 attempts" in caplog.text


class FlakyFeatureGroup(FakeFeatureGroup):
    def __init__(self, failures, error=JobExecutionException):
        super().__init__()
        self.failures = failures
        self.error = error
        self.calls = 0

    def insert(self, frame, **options):
        self.calls += 1
        if self.calls <= self.failures:
            raise self.error("secret-detail")
        super().insert(frame, **options)


def run_with(monkeypatch, observation_group, feature_group, waits):
    now = pd.Timestamp("2026-12-12T12:00:00Z")
    source = fixture_history(monkeypatch, now)
    run_ingestion(
        fetcher=lambda: source,
        feature_groups=(observation_group, feature_group),
        now=now,
        sleep=waits.append,
        upsert_wait_seconds=0,
    )


def test_upsert_that_succeeds_first_time_is_called_once(monkeypatch):
    groups = FlakyFeatureGroup(0), FlakyFeatureGroup(0)
    waits = []

    run_with(monkeypatch, *groups, waits)

    assert [group.calls for group in groups] == [1, 1]
    assert waits == []


def test_upsert_is_retried_after_a_job_failure(monkeypatch, caplog):
    caplog.set_level("INFO")
    groups = FlakyFeatureGroup(1), FlakyFeatureGroup(0)
    waits = []

    run_with(monkeypatch, *groups, waits)

    assert [group.calls for group in groups] == [2, 1]
    assert waits == [0]
    assert len(groups[0].rows) == 48
    assert "attempt 1/3 failed: JobExecutionException" in caplog.text
    assert "attempt 2/3 succeeded" in caplog.text
    assert "secret-detail" not in caplog.text


def test_upsert_raises_after_three_job_failures(monkeypatch, caplog):
    groups = FlakyFeatureGroup(3), FlakyFeatureGroup(0)
    waits = []

    with pytest.raises(IngestionError, match="JobExecutionException"):
        run_with(monkeypatch, *groups, waits)

    assert [group.calls for group in groups] == [3, 0]
    assert waits == [0, 0]
    assert "attempt 3/3 failed" in caplog.text
    assert "secret-detail" not in caplog.text


def test_other_upsert_errors_are_not_retried(monkeypatch):
    groups = FlakyFeatureGroup(1, ValueError), FlakyFeatureGroup(0)
    waits = []

    with pytest.raises(IngestionError, match="ValueError"):
        run_with(monkeypatch, *groups, waits)

    assert groups[0].calls == 1
    assert waits == []


SECRET = "secret-detail"


def rest_error(status, error_code=270000):
    """A real RestAPIError with a secret in the URL, headers and every message."""
    response = requests.Response()
    response.status_code = status
    response.reason = SECRET
    response.headers["Authorization"] = SECRET
    response._content = json.dumps(
        {"errorCode": error_code, "errorMsg": SECRET, "usrMsg": SECRET}
    ).encode()
    return lambda _: RestAPIError(f"https://example.invalid/?key={SECRET}", response)


def test_rest_error_503_is_retried_until_it_succeeds(monkeypatch, caplog):
    caplog.set_level("INFO")
    groups = FlakyFeatureGroup(1, rest_error(503)), FlakyFeatureGroup(0)
    waits = []

    run_with(monkeypatch, *groups, waits)

    assert [group.calls for group in groups] == [2, 1]
    assert waits == [0]
    assert "RestAPIError (HTTP status 503, Hopsworks error code 270000)" in caplog.text
    assert "attempt 2/3 succeeded" in caplog.text
    assert SECRET not in caplog.text


def test_rest_error_503_three_times_is_raised(monkeypatch, caplog):
    groups = FlakyFeatureGroup(3, rest_error(503)), FlakyFeatureGroup(0)
    waits = []

    with pytest.raises(IngestionError, match="RestAPIError"):
        run_with(monkeypatch, *groups, waits)

    assert [group.calls for group in groups] == [3, 0]
    assert waits == [0, 0]
    assert "attempt 3/3 failed" in caplog.text
    assert SECRET not in caplog.text


@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_other_rest_errors_are_not_retried(monkeypatch, caplog, status):
    groups = FlakyFeatureGroup(1, rest_error(status)), FlakyFeatureGroup(0)
    waits = []

    with pytest.raises(IngestionError, match="RestAPIError"):
        run_with(monkeypatch, *groups, waits)

    assert [group.calls for group in groups] == [1, 0]
    assert waits == []
    assert f"HTTP status {status}" in caplog.text
    assert SECRET not in caplog.text


def test_an_error_code_that_is_not_a_number_is_not_logged(monkeypatch, caplog):
    groups = FlakyFeatureGroup(1, rest_error(401, error_code=SECRET)), FlakyFeatureGroup(0)

    with pytest.raises(IngestionError):
        run_with(monkeypatch, *groups, [])

    assert "Hopsworks error code unknown" in caplog.text
    assert SECRET not in caplog.text


def run_guarded(monkeypatch, observation_group, feature_group, waits):
    now = pd.Timestamp("2026-12-12T12:00:00Z")
    source = fixture_history(monkeypatch, now)
    run_ingestion(
        fetcher=lambda: source,
        feature_groups=(observation_group, feature_group),
        now=now,
        sleep=waits.append,
        guard_timeout_seconds=0.003,
        guard_poll_seconds=0.001,
    )


def test_guard_proceeds_when_the_last_execution_is_final(monkeypatch, caplog):
    caplog.set_level("INFO")
    groups = FlakyFeatureGroup(0), FlakyFeatureGroup(0)
    waits = []

    run_guarded(monkeypatch, *groups, waits)

    assert [group.calls for group in groups] == [1, 1]
    assert waits == []
    assert caplog.text.count("last execution 7, state FINISHED") == 2


def test_guard_waits_for_an_unfinished_execution(monkeypatch, caplog):
    caplog.set_level("INFO")
    groups = FlakyFeatureGroup(0), FlakyFeatureGroup(0)
    groups[1].materialization_job = FakeJob("UNDEFINED", "UNDEFINED", "KILLED")
    waits = []

    run_guarded(monkeypatch, *groups, waits)

    assert [group.calls for group in groups] == [1, 1]
    assert waits == [0.001, 0.001]
    assert "karachi_features: last execution 7, state RUNNING" in caplog.text


def test_guard_fails_before_insert_when_the_execution_never_finishes(monkeypatch):
    groups = FlakyFeatureGroup(0), FlakyFeatureGroup(0)
    groups[1].materialization_job = FakeJob("UNDEFINED")
    waits = []

    with pytest.raises(IngestionError, match="execution 7, state RUNNING"):
        run_guarded(monkeypatch, *groups, waits)

    assert [group.calls for group in groups] == [1, 0]
    assert waits == [0.001] * 3


class WarningFeatureGroup(FakeFeatureGroup):
    def __init__(self, warn):
        super().__init__()
        self.warn = warn
        self.calls = 0

    def insert(self, frame, **options):
        self.calls += 1
        self.warn()
        super().insert(frame, **options)


def client_skip_warning():
    """Run the client's own check, so a changed message fails this test."""
    job = SimpleNamespace(
        name="x_offline_fg_materialization",
        get_final_state=lambda: "UNDEFINED",
        get_url=lambda: SECRET,
    )
    assert Job._is_materialization_running(job, SECRET)


def test_skipped_launch_is_an_error_without_secrets(monkeypatch, caplog):
    caplog.set_level("INFO")
    groups = FlakyFeatureGroup(0), WarningFeatureGroup(client_skip_warning)
    waits = []

    with pytest.raises(IngestionError, match="not materialized") as error:
        run_guarded(monkeypatch, *groups, waits)

    assert groups[1].calls == 1
    assert waits == []
    assert SECRET not in str(error.value)
    assert SECRET not in caplog.text


def test_the_warning_is_caught_even_if_warnings_are_ignored(monkeypatch):
    groups = WarningFeatureGroup(client_skip_warning), FlakyFeatureGroup(0)

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with pytest.raises(IngestionError, match="not materialized"):
            run_guarded(monkeypatch, *groups, [])

    assert groups[1].calls == 0


def test_an_unrelated_warning_is_not_an_error(monkeypatch):
    def unrelated():
        warnings.warn("Some other client notice.")

    groups = WarningFeatureGroup(unrelated), FlakyFeatureGroup(0)

    run_guarded(monkeypatch, *groups, [])

    assert groups[1].calls == 1
    assert SKIPPED_WARNING not in "Some other client notice."


def test_guard_messages_drop_text_that_is_not_a_state_or_number(monkeypatch, caplog):
    caplog.set_level("INFO")

    class SecretJob:
        def get_executions(self):
            return [SimpleNamespace(id=SECRET, state=SECRET, final_status="UNDEFINED")]

    groups = FlakyFeatureGroup(0), FlakyFeatureGroup(0)
    groups[0].materialization_job = SecretJob()

    with pytest.raises(IngestionError, match="execution unknown, state unknown") as error:
        run_guarded(monkeypatch, *groups, [])

    assert SECRET not in str(error.value)
    assert SECRET not in caplog.text

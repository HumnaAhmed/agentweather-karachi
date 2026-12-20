import csv

import pandas as pd
import pytest
from hsfs.client.exceptions import RestAPIError

from agentweather import logstore, store
from agentweather.llm import client


class FakeJob:
    def get_executions(self):
        return []


class FakeGroup:
    """Behaves like a feature group for upsert_rows and the guards."""

    def __init__(self, name, error=None):
        self.features = [
            logstore.Feature(column, kind)
            for column, kind in logstore.TABLES[name].columns.items()
        ]
        self.materialization_job = FakeJob()
        self.error = error
        self.inserted = []

    def insert(self, frame, **options):
        if self.error:
            raise self.error
        self.inserted.append((frame, options))


def alert(**changes):
    return {"event_id": 1, "created_at": 946684800, "metric": "aqi", "level": "info"} | changes


@pytest.mark.parametrize("name", logstore.TABLES)
def test_keys_and_times_are_bigint_and_no_column_is_a_timestamp(name):
    table = logstore.TABLES[name]
    assert table.columns[table.key] == "bigint"
    assert table.columns["created_at"] == "bigint"
    assert table.columns[table.order_by] == "bigint"
    assert "timestamp" not in table.columns.values()


def test_dashboard_columns_are_all_present():
    from agentweather import dashboard_data as data

    for frame_name, (group, version) in data.GROUPS.items():
        if frame_name != "observations":
            assert version == logstore.VERSION
            assert set(data.COLUMNS[frame_name]) <= set(logstore.TABLES[group].columns)


def test_rows_reach_the_group_with_its_columns_and_types():
    group = FakeGroup("alert_log")
    assert logstore.write_rows("alert_log", [alert(peak_value=160)], group=group)
    frame, options = group.inserted[0]
    assert list(frame.columns) == list(logstore.TABLES["alert_log"].columns)
    assert options["operation"] == "upsert"
    assert frame["created_at"].dtype == "Int64" and frame["event_id"].iloc[0] == 1
    assert frame["first_hour"].isna().all() and frame["peak_value"].iloc[0] == 160.0


def test_large_ids_survive_the_cast():
    group = FakeGroup("alert_log")
    big = logstore.to_frame("alert_log", [alert(event_id=1_800_000_000_000_999)])
    logstore.upsert("alert_log", group, big.to_dict("records"))
    assert group.inserted[0][0]["event_id"].iloc[0] == 1_800_000_000_000_999


def test_a_failed_write_is_kept_locally_and_does_not_raise(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(logstore, "UNSENT_DIR", tmp_path)
    group = FakeGroup("alert_log", error=PermissionError("secret host"))
    assert logstore.write_rows("alert_log", [alert()], group=group) is False
    with (tmp_path / "alert_log_unsent.csv").open(encoding="utf-8") as handle:
        assert next(csv.DictReader(handle))["metric"] == "aqi"
    assert "PermissionError" in caplog.text and "secret host" not in caplog.text


def test_login_failure_does_not_raise(tmp_path, monkeypatch):
    def fail():
        raise store.HopsworksConfigurationError("missing")

    monkeypatch.setattr(logstore, "UNSENT_DIR", tmp_path)
    monkeypatch.setattr(store, "login", fail)
    assert logstore.write_rows("alert_log", [alert()]) is False


def test_temporary_server_errors_are_retried(tmp_path, monkeypatch):
    class Response:
        status_code = 503

        def json(self):
            return {}

        content = b""
        reason = ""
        url = ""

    monkeypatch.setattr(logstore, "UNSENT_DIR", tmp_path)
    waits = []
    group = FakeGroup("alert_log", error=RestAPIError("url", Response()))
    assert logstore.write_rows("alert_log", [alert()], group=group, sleep=waits.append) is False
    assert waits == [logstore.RETRY_SECONDS] * 2


def test_bad_rows_are_rejected():
    with pytest.raises(ValueError):
        logstore.to_frame("alert_log", [alert(nonsense=1)])
    with pytest.raises(ValueError):
        logstore.to_frame("alert_log", [alert(event_id=None)])
    assert logstore.write_rows("alert_log", [])


def test_the_sink_sends_failures_to_both_tables():
    written = {}

    def write(name, rows):
        written[name] = rows
        return True

    def broken(prompt):
        raise client.ProviderError("HTTPError", 500)

    sink = logstore.FeatureStoreSink(write=write)
    client.generate("p", "a", "b", "t", providers=(client.Provider("fake", "a", broken),),
                    sinks=(sink,))
    assert sink.flush()
    assert [r["status"] for r in written["agent_call_log"]] == ["failed", "fallback_template"]
    assert written["agent_failure_log"] == written["agent_call_log"]
    assert sink.pending == []
    pd.testing.assert_index_equal(
        logstore.to_frame("agent_call_log", written["agent_call_log"]).columns,
        pd.Index(logstore.TABLES["agent_call_log"].columns),
    )

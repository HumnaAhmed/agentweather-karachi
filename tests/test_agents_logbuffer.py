from agentweather import logstore
from agentweather.agents.logbuffer import LogBuffer


def test_flush_writes_once_per_table_with_rows_and_survives_errors(tmp_path, monkeypatch):
    monkeypatch.setattr(logstore, "UNSENT_DIR", tmp_path)
    log = LogBuffer()
    log.add("drift_log", [{"event_id": 1}, {"event_id": 2}])
    log.add("alert_log", [{"event_id": 3}])
    calls = []

    def write(name, rows):
        calls.append((name, len(rows)))
        if name == "alert_log":
            raise RuntimeError("boom")
        return True

    result = log.flush(write)
    assert sorted(calls) == [("alert_log", 1), ("drift_log", 2)]
    assert (tmp_path / "alert_log_unsent.csv").exists()
    assert result["drift_log"][:2] == (2, True)
    assert result["alert_log"][:2] == (1, False)
    assert log.counts() == {}

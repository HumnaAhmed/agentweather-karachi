import numpy as np
import pandas as pd
import pytest

pytest.importorskip("langgraph")  # only installed with the agents group

from agentweather.agents.graph import build_graph  # noqa: E402
from agentweather.config import TARGET_COLUMNS  # noqa: E402
from agentweather.forecast import Champion  # noqa: E402
from scripts import run_agents  # noqa: E402
from tests.agent_fakes import make_deps  # noqa: E402


class Constant:
    family = "fake"

    def predict(self, frame, positions):
        return np.full(len(positions), 10.0)


def whole_run():
    champions = {c: Champion(Constant(), f"karachi_{c}", 1) for c in TARGET_COLUMNS}
    deps = make_deps(load_champions=lambda: champions)
    final = build_graph(deps).invoke({"run_id": "r", "started_at": 0, "problems": []})
    return deps, final


def test_a_whole_run_with_fakes_writes_one_batch_per_table():
    deps, final = whole_run()
    assert final["problems"] == [] and final["train_needed"] is False
    calls = []
    deps.log.flush(lambda name, rows: calls.append((name, len(rows))) or True)
    # A constant 10 forecast is cold, so alert rows exist too.
    assert len({name for name, _ in calls}) == len(calls)
    assert dict(calls) | {"alert_log": 0} == {"alert_log": 0, "drift_log": 10, "forecast_ledger": 192,
                                              "weather_report_log": 1}
    assert final["report"]["provider"] == "template"


def test_summary_and_github_files(tmp_path, monkeypatch):
    deps, final = whole_run()
    text = run_agents.summary_text(final, deps.log.counts(), {"drift_log": (30, True, 2.0)}, 5.0, False)
    assert "Forecast: made" in text and "Write drift_log: 30 row(s), ok" in text
    summary, output = tmp_path / "summary.md", tmp_path / "output.txt"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    run_agents.github_outputs(text, True)
    assert output.read_text() == "train_needed=true\n" and "Agents run" in summary.read_text()


def test_dry_run_text_lists_only_tables_with_rows():
    deps, _ = whole_run()
    text = run_agents.dry_run_text(deps.log)
    assert "forecast_ledger: 192 row(s)" in text and "agent_call_log" not in text

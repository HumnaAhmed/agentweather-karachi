import pytest

pytest.importorskip("langgraph")  # only installed with the agents group

from agentweather.agents.graph import build_graph  # noqa: E402
from tests.agent_fakes import make_deps  # noqa: E402


def run(deps, factories):
    return build_graph(deps, factories).invoke({"run_id": "r", "started_at": 0, "problems": []})


def test_nodes_run_in_order():
    seen = []

    def step(name):
        def work(state, deps):
            seen.append(name)
            return {}
        return work

    names = ("forecast", "alert", "report", "drift")
    run(make_deps(), {name: step(name) for name in names})
    assert seen == list(names)


def test_a_failing_node_is_logged_and_later_nodes_continue():
    seen = []

    def broken(state, deps):
        raise KeyError("secret-looking text")

    def after(state, deps):
        seen.append("drift")
        return {}

    deps = make_deps()
    final = run(deps, {"forecast": broken, "alert": lambda s, d: {}, "report": lambda s, d: {},
                       "drift": after})
    assert seen == ["drift"]
    assert final["problems"] == ["forecast: KeyError"]
    (row,) = deps.log.rows["agent_failure_log"]
    assert (row["status"], row["error"], row["agent"], row["purpose"]) == (
        "failed", "KeyError", "forecast", "node_error")
    assert "secret-looking" not in str(row)


def test_problems_from_several_nodes_add_up():
    def bad(state, deps):
        raise ValueError

    final = run(make_deps(), {"forecast": bad, "alert": bad, "report": lambda s, d: {},
                              "drift": lambda s, d: {}})
    assert final["problems"] == ["forecast: ValueError", "alert: ValueError"]

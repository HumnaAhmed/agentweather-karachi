"""forecast -> alert -> report -> drift, each node getting its dependencies."""

from langgraph.graph import END, START, StateGraph

from agentweather.agents import alert_agent, drift_agent, forecast_agent, report_agent
from agentweather.agents.guard import guarded
from agentweather.agents.state import Deps, RunState


FACTORIES = {
    "forecast": forecast_agent.run,
    "alert": alert_agent.run,
    "report": report_agent.run,
    "drift": drift_agent.run,
}


def build_graph(deps: Deps, factories: dict | None = None):
    """A compiled graph. ``factories`` replaces nodes, for tests."""
    factories = {**FACTORIES, **(factories or {})}
    graph = StateGraph(RunState)
    previous = START
    for name, work in factories.items():
        graph.add_node(name, guarded(name, deps, lambda state, work=work: work(state, deps)))
        graph.add_edge(previous, name)
        previous = name
    graph.add_edge(previous, END)
    return graph.compile()

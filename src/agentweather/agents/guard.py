"""A node never raises into the graph."""

from collections.abc import Callable

from agentweather.agents.state import Deps, RunState


def guarded(name: str, deps: Deps, work: Callable[[RunState], dict | None]):
    def node(state: RunState) -> dict:
        try:
            return work(state) or {}
        except Exception as error:
            # Only the class name: messages can carry hosts and project names.
            kind = type(error).__name__
            deps.log.add_failure(name, "node_error", kind)
            return {"problems": [f"{name}: {kind}"]}

    return node

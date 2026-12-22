"""The shared state of one run and the things every node is given."""

import operator
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, TypedDict

import pandas as pd

from agentweather.agents.logbuffer import LogBuffer


class RunState(TypedDict, total=False):
    run_id: str
    started_at: int  # UTC epoch seconds
    forecast: pd.DataFrame  # target_time_utc, metric, value, model_name, model_version, origin_time_utc
    features: pd.DataFrame  # karachi_features as read by the forecast node
    ledger: pd.DataFrame  # recent ledger rows, with the actuals filled in this run
    alerts: list[dict]
    report: dict
    drift: list[dict]
    train_needed: bool
    # Appended to by every node, never replaced.
    problems: Annotated[list[str], operator.add]


@dataclass
class Deps:
    """Everything a node touches outside memory, so tests can pass fakes."""

    log: LogBuffer
    read_features: Callable[[], pd.DataFrame]
    load_champions: Callable[[], dict]
    # (since_epoch) -> frame with timestamp_utc and the 8 target columns
    read_observations: Callable[[int], pd.DataFrame]
    # (since_epoch) -> ledger rows whose created_at is at or after it
    read_ledger: Callable[[int], pd.DataFrame]
    # (since_epoch) -> drift_log rows whose created_at is at or after it
    read_drift_log: Callable[[int], pd.DataFrame]
    # target -> (validation RMSE or None, where it came from)
    validation_rmse: Callable[[str], tuple[float | None, str]]
    # generate(prompt, agent_name, purpose, fallback_text) -> llm.client.Generation
    generate: Callable
    now: Callable[[], pd.Timestamp] = lambda: pd.Timestamp.now(tz="UTC")

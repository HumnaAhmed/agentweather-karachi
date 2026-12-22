"""Fake dependencies for the agent tests. Nothing here touches the network."""

import pandas as pd

from agentweather.agents.logbuffer import LogBuffer
from agentweather.agents.state import Deps
from agentweather.config import TARGET_COLUMNS
from agentweather.llm.client import Generation

NOW = pd.Timestamp("2026-12-22 12:30", tz="UTC")


def features(newest: str = "2026-12-22 12:00", hours: int = 72) -> pd.DataFrame:
    times = pd.date_range(end=pd.Timestamp(newest, tz="UTC"), periods=hours, freq="h")
    return pd.DataFrame({"timestamp_utc": times, **{c: 1.0 for c in TARGET_COLUMNS}})


def empty_ledger() -> pd.DataFrame:
    from agentweather import logstore

    return pd.DataFrame(columns=list(logstore.TABLES["forecast_ledger"].columns))


def empty_drift_log() -> pd.DataFrame:
    from agentweather import logstore

    return pd.DataFrame(columns=list(logstore.TABLES["drift_log"].columns))


def template_generate(prompt, agent_name, purpose, fallback_text):
    return Generation(fallback_text, "template", "template", 3)


def make_deps(**overrides) -> Deps:
    values = dict(
        log=LogBuffer(),
        read_features=lambda: features(),
        load_champions=lambda: {},
        read_observations=lambda since: pd.DataFrame(columns=["timestamp_utc", *TARGET_COLUMNS]),
        read_ledger=lambda since: empty_ledger(),
        read_drift_log=lambda since: empty_drift_log(),
        validation_rmse=lambda target: (1.0, "fake"),
        generate=template_generate,
        now=lambda: NOW,
    )
    values.update(overrides)
    return Deps(**values)

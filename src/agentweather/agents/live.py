"""The real dependencies: Feature Store reads, the Model Registry and Groq."""

import functools
import logging

import pandas as pd

from agentweather import logstore, store, training
from agentweather.agents import degraded
from agentweather.agents.logbuffer import LogBuffer
from agentweather.agents.state import Deps
from agentweather.config import TARGET_COLUMNS
from agentweather.forecast import model_name
from agentweather.llm.client import TEMPLATE, TEMPLATE_LEVEL, Generation, generate
from agentweather.registry import HopsworksModelStore, load_card, load_champions
from agentweather.sources._common import TIME_COLUMN


logger = logging.getLogger(__name__)
OBSERVATIONS_VERSION = store.FEATURE_GROUP_VERSION


def _read_since(feature_store, name: str, version: int, column: str, since: int,
                columns: list[str]) -> pd.DataFrame:
    """Rows of a feature group whose ``column`` is at or after ``since``."""
    with logstore._quiet():
        group = feature_store.get_feature_group(name, version=version)
        if group is None:
            return pd.DataFrame(columns=columns)
        frame = group.filter(group[column] >= since).read(dataframe_type="pandas")
    return frame


def _only_real(frame: pd.DataFrame) -> pd.DataFrame:
    return frame.loc[frame["created_at"] != 946684800].reset_index(drop=True) \
        if "created_at" in frame else frame


def template_only(prompt, agent_name, purpose, fallback_text) -> Generation:
    """For --no-llm and for dry runs: no call, no log row."""
    return Generation(fallback_text, TEMPLATE, TEMPLATE, TEMPLATE_LEVEL)


def build(log: LogBuffer, *, use_llm: bool) -> tuple[Deps, callable, degraded.Source]:
    """The live Deps, a write function for LogBuffer.flush and the feature source."""
    project = store.login()
    with logstore._quiet():
        feature_store = project.get_feature_store()
    model_store = HopsworksModelStore()

    def read_observations(since: int) -> pd.DataFrame:
        frame = _read_since(feature_store, store.OBSERVATIONS_GROUP, OBSERVATIONS_VERSION,
                            store.EPOCH_COLUMN, since, [TIME_COLUMN, *TARGET_COLUMNS])
        frame[TIME_COLUMN] = pd.to_datetime(frame[TIME_COLUMN], utc=True)
        return frame

    def read_log(name: str):
        columns = list(logstore.TABLES[name].columns)

        def read(since: int) -> pd.DataFrame:
            frame = _read_since(feature_store, name, logstore.VERSION, "created_at", since,
                                columns)
            return _only_real(frame)

        return read

    def validation_rmse(target: str) -> tuple[float | None, str]:
        """The champion's validation RMSE: registry metrics first, the model card second."""
        name = model_name(target)
        version = model_store.latest_version(name)
        if version is None:
            return None, f"{name} is not registered"
        try:
            with logstore._quiet():
                model = model_store.registry.get_model(name, version=version)
            value = (model.training_metrics or {}).get("rmse")
            if value is not None:
                return float(value), f"Model Registry metrics of {name} v{version}"
        except Exception as error:
            logger.warning("Registry metrics of %s not read (%s).", name, type(error).__name__)
        try:
            found = load_card(model_store, name)
            value = found[1]["validation_metrics"]["rmse"]
            if value is not None:
                return float(value), f"model card of {name} v{found[0]}"
        except Exception as error:
            logger.warning("Model card of %s not read (%s).", name, type(error).__name__)
        return None, f"validation RMSE of {name} not readable"

    llm = functools.partial(generate, sinks=(log,)) if use_llm else template_only
    source = degraded.choose_source(
        training.read_features, pd.Timestamp.now(tz="UTC"), off=degraded.writes_off()
    )

    def read_features() -> pd.DataFrame:
        if source.features is None:
            raise LookupError("No features are available.")
        return source.features

    deps = Deps(
        log=log,
        read_features=read_features,
        load_champions=lambda: load_champions(model_store),
        read_observations=read_observations,
        read_ledger=read_log("forecast_ledger"),
        read_drift_log=read_log("drift_log"),
        validation_rmse=validation_rmse,
        generate=llm,
    )

    def write(name: str, rows: list[dict]) -> bool:
        if source.writes_off:
            return degraded.keep_only(name, rows)
        if source.degraded:
            return degraded.write_once(name, rows, feature_store)
        return logstore.write_rows(name, rows, group=logstore.open_group(name, feature_store))

    return degraded.adapt(deps, source), write, source

"""One registered model per target in the Hopsworks Model Registry.

The newest version of karachi_<target> is the current champion, because a
version is only added when a candidate wins.
"""

import contextlib
import io
import json
import math
import platform
import tempfile
from dataclasses import dataclass
from importlib.metadata import version as library_version
from pathlib import Path

import pandas as pd

from agentweather import model_config as config
from agentweather.config import TARGET_COLUMNS
from agentweather.forecast import Champion, model_name
from agentweather.lstm import INPUT_NAMES
from agentweather.models_ml import RANDOM_STATE
from agentweather.predictors import load_predictor, save_predictor
from agentweather.sources._common import TIME_COLUMN
from agentweather.splits import HORIZON
from agentweather.store import login
from agentweather.training import TrainingRun, score_rows


CARD_FILE = "model_card.json"
METRICS = ("rmse", "mae", "r2")
LIBRARIES = ("numpy", "pandas", "scikit-learn", "statsmodels", "tensorflow-cpu", "keras", "joblib")


class HopsworksModelStore:
    """The three registry calls the daily run needs, with the client's output hidden."""

    def __init__(self):
        with self._quiet():
            self.registry = login().get_model_registry()

    @staticmethod
    @contextlib.contextmanager
    def _quiet():
        sink = io.StringIO()
        with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
            yield

    def latest_version(self, name: str) -> int | None:
        with self._quiet():
            models = self.registry.get_models(name)
        return max((model.version for model in models), default=None)

    def download(self, name: str, version: int, into: Path) -> Path:
        with self._quiet():
            model = self.registry.get_model(name, version=version)
            return Path(model.download(str(into)))

    def register(self, name: str, folder: Path, metrics: dict, description: str) -> int:
        with self._quiet():
            model = self.registry.python.create_model(
                name=name, metrics=metrics, description=description
            )
            model.save(str(folder))
        return model.version


@dataclass
class Decision:
    target: str
    registered_version: int | None
    registered_family: str | None
    registered_rmse: float | None
    candidate_family: str
    candidate_rmse: float
    action: str
    reason: str
    version_after: int | None
    artifact_bytes: int | None
    validation_rows: int = 0
    wet_rows: int = 0


def _finite(value) -> float | None:
    return float(value) if value is not None and math.isfinite(value) else None


def _window(part) -> dict:
    return {
        "first": part[TIME_COLUMN].iloc[0].isoformat(),
        "last": part[TIME_COLUMN].iloc[-1].isoformat(),
        "rows": len(part),
    }


def _input_columns(predictor) -> list[str]:
    if predictor.family == "lstm":
        return list(INPUT_NAMES)
    if predictor.family == "baseline":
        return [predictor.column]
    if predictor.family == "sarimax":
        return [predictor.column, "hour of day of the target time"]
    return list(predictor.model.features)


def model_card(run: TrainingRun, predictor, metrics: dict, baseline: dict) -> dict:
    """Describes a model. It holds nothing from the environment."""
    window = run.windows[predictor.column]
    return {
        "target": predictor.column,
        "family": predictor.family,
        "input_columns": _input_columns(predictor),
        "output_name": f"target_{predictor.column}",
        "training_window": _window(window.train),
        "validation_window": _window(window.validation)
        | {"rows_scored": len(window.scored), "wet_rows": window.wet_rows},
        "data_snapshot_time": run.frame[TIME_COLUMN].max().isoformat(),
        "validation_metrics": {name: _finite(metrics[name]) for name in METRICS},
        "baseline_metrics": {name: _finite(baseline[name]) for name in METRICS},
        "baseline_retained": predictor.family == "baseline",
        "random_seed": RANDOM_STATE,
        "library_versions": {"python": platform.python_version()}
        | {name: library_version(name) for name in LIBRARIES},
    }


def _registry_metrics(card: dict) -> dict:
    """The registry takes numbers only, so undefined values are left out."""
    metrics = dict(card["validation_metrics"])
    metrics |= {f"baseline_{name}": value for name, value in card["baseline_metrics"].items()}
    return {name: value for name, value in metrics.items() if value is not None}


def folder_bytes(folder: Path) -> int:
    return sum(path.stat().st_size for path in folder.rglob("*") if path.is_file())


def _current_rmse(run: TrainingRun, store, column: str, version: int, workdir: Path):
    """Score the registered model: (family, rmse, rows it trained on, problem).

    Download errors propagate.
    """
    folder = store.download(model_name(column), version, workdir / "current")
    window = run.windows[column]
    try:
        predictor = load_predictor(folder)
        rmse = score_rows(predictor, run.frame, window.scored)["rmse"]
        card = json.loads((folder / CARD_FILE).read_text(encoding="utf-8"))
        # Training targets reach 24 hours past the last training row.
        reached = pd.Timestamp(card["training_window"]["last"]) + HORIZON
        seen = int((run.frame[TIME_COLUMN].iloc[window.scored] <= reached).sum())
    except Exception as error:
        return None, None, 0, type(error).__name__
    return predictor.family, rmse, seen, None


def decide_target(
    run: TrainingRun, store, column: str, *, dry_run: bool, margin: float
) -> Decision:
    rows = run.results.loc[run.results["target"] == column].set_index("family")
    family = rows.index[rows["champion"]][0]
    candidate = rows.loc[family]
    window = run.windows[column]
    predictor = run.predictors[column, family]
    name = model_name(column)

    version = store.latest_version(name)
    old_family, old_rmse = None, None
    with tempfile.TemporaryDirectory() as directory:
        workdir = Path(directory)
        if version is None:
            win, reason = True, "first registration"
        else:
            try:
                old_family, old_rmse, seen, problem = _current_rmse(
                    run, store, column, version, workdir
                )
            except Exception as error:
                # Probably the network; do not overwrite a model that was never looked at.
                win, reason = False, f"registered model not downloaded ({type(error).__name__})"
            else:
                if not window.enough_wet:
                    win = False
                    reason = f"only {window.wet_rows} wet rows in {window.days} days"
                elif problem:
                    win, reason = True, f"registered model could not be scored ({problem})"
                else:
                    win = bool(candidate["rmse"] < old_rmse * (1 - margin))
                    reason = f"RMSE lower by {margin:.0%} or more" if win else (
                        f"RMSE not lower by {margin:.0%}"
                    )
                    if seen:
                        # An advantage for the old model, so say so.
                        reason += f"; registered model trained on {seen} of these rows"

        card = model_card(run, predictor, candidate, rows.loc["baseline"])
        artifact = workdir / "new"
        size, after = None, version
        if win:
            save_predictor(predictor, artifact)
            (artifact / CARD_FILE).write_text(json.dumps(card, indent=2), encoding="utf-8")
            size = folder_bytes(artifact)
            if not dry_run:
                description = f"24 hour forecast of {column}, family {family}"
                after = store.register(name, artifact, _registry_metrics(card), description)

    if not win:
        action = "kept"
    else:
        action = "registered" if version is None else "replaced"
        if dry_run:
            action = {"registered": "would register", "replaced": "would replace"}[action]
    return Decision(
        column, version, old_family, old_rmse, family, float(candidate["rmse"]),
        action, reason, after, size, len(window.scored), window.wet_rows,
    )


def decide(
    run: TrainingRun, store, *, dry_run: bool = False, margin: float = config.REPLACEMENT_MARGIN
) -> list[Decision]:
    targets = run.results["target"].unique()
    return [decide_target(run, store, column, dry_run=dry_run, margin=margin) for column in targets]


def load_card(store, name: str) -> tuple[int, dict, int] | None:
    """Version, model card and artifact size of the newest version."""
    version = store.latest_version(name)
    if version is None:
        return None
    with tempfile.TemporaryDirectory() as directory:
        folder = store.download(name, version, Path(directory) / "model")
        card = json.loads((folder / CARD_FILE).read_text(encoding="utf-8"))
        return version, card, folder_bytes(folder)


def load_champions(store=None) -> dict[str, Champion]:
    """Everything forecast_next_24h needs, from the newest version of each target."""
    store = store or HopsworksModelStore()
    champions = {}
    for column in TARGET_COLUMNS:
        name = model_name(column)
        version = store.latest_version(name)
        if version is None:
            raise LookupError(f"No registered model named {name}.")
        with tempfile.TemporaryDirectory() as directory:
            folder = store.download(name, version, Path(directory) / "model")
            champions[column] = Champion(load_predictor(folder), name, version)
    return champions

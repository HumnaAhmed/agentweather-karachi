import json
import shutil

import numpy as np
import pandas as pd
import pytest
from sklearn.dummy import DummyRegressor

from agentweather import registry
from agentweather.predictors import BaselinePredictor, RowPredictor
from agentweather.training import TrainingRun


SECRET = "very-secret-value"


class FakeStore:
    def __init__(self, root):
        self.root = root
        self.versions = {}
        self.broken = False

    def latest_version(self, name):
        return max(self.versions.get(name, {}), default=None)

    def download(self, name, version, into):
        if self.broken:
            raise ConnectionError(SECRET)
        shutil.copytree(self.versions[name][version], into)
        return into

    def register(self, name, folder, metrics, description):
        version = (self.latest_version(name) or 0) + 1
        target = self.root / name / str(version)
        shutil.copytree(folder, target)
        self.versions.setdefault(name, {})[version] = target
        return version


def constant(value):
    model = DummyRegressor(strategy="constant", constant=value).fit([[0]], [0])
    model.features = ["aqi"]
    return RowPredictor("aqi", "ridge", model)


def make_run(candidate):
    """Actual target is always 10; the baseline says 14, so its RMSE is 4."""
    times = pd.date_range("2026-01-01", periods=10, freq="h", tz="UTC")
    frame = pd.DataFrame({"timestamp_utc": times, "aqi": 14.0, "target_aqi": 10.0})
    predictors = {("aqi", "baseline"): BaselinePredictor("aqi")}
    rmse = {"baseline": 4.0}
    if candidate is not None:
        predictors["aqi", "ridge"] = constant(candidate)
        rmse["ridge"] = abs(candidate - 10.0)
    winner = min(rmse, key=rmse.get)
    results = pd.DataFrame(
        [
            {"target": "aqi", "family": f, "rmse": v, "mae": v, "r2": np.nan, "champion": f == winner}
            for f, v in rmse.items()
        ]
    )
    return TrainingRun(frame, frame.iloc[:5], frame.iloc[5:], list(range(5, 10)), predictors, results, {})


def decide(store, candidate, **options):
    (decision,) = registry.decide(make_run(candidate), store, **options)
    return decision


@pytest.fixture(name="store")
def fixture_store(tmp_path):
    return FakeStore(tmp_path)


def test_first_registration(store):
    decision = decide(store, 12.0)

    assert (decision.action, decision.version_after) == ("registered", 1)
    assert decision.artifact_bytes > 0


def test_a_better_candidate_replaces_the_model(store):
    decide(store, 12.0)

    decision = decide(store, 11.0)

    assert (decision.action, decision.version_after) == ("replaced", 2)
    assert (decision.registered_rmse, decision.candidate_rmse) == (2.0, 1.0)


@pytest.mark.parametrize("candidate", [12.0, 13.0])
def test_an_equal_or_worse_candidate_is_not_registered(store, candidate):
    decide(store, 12.0)

    decision = decide(store, candidate)

    assert (decision.action, decision.version_after) == ("kept", 1)


def test_the_margin_must_be_exceeded(store):
    decide(store, 12.0)

    assert decide(store, 11.5, margin=0.5).action == "kept"


def test_the_baseline_is_registered_and_retained(store):
    first = decide(store, None)
    second = decide(store, 20.0)

    assert (first.candidate_family, first.action) == ("baseline", "registered")
    assert (second.candidate_family, second.action) == ("baseline", "kept")
    card = json.loads((store.versions["karachi_aqi"][1] / registry.CARD_FILE).read_text())
    assert card["baseline_retained"] is True
    assert card["validation_metrics"]["r2"] is None


def test_dry_run_registers_nothing(store):
    decision = decide(store, 12.0, dry_run=True)

    assert decision.action == "would register"
    assert store.versions == {}


def test_a_failed_download_keeps_the_registered_model(store):
    decide(store, 12.0)
    store.broken = True

    decision = decide(store, 10.0)

    assert decision.action == "kept"
    assert "ConnectionError" in decision.reason
    assert SECRET not in decision.reason


def test_a_model_that_cannot_be_scored_is_replaced(store):
    decide(store, 12.0)
    (store.versions["karachi_aqi"][1] / "model.joblib").write_bytes(b"not a model")

    assert decide(store, 13.0).action == "replaced"


def test_nothing_secret_reaches_the_artifact(store, monkeypatch):
    for name in ("HOPSWORKS_API_KEY", "HOPSWORKS_PROJECT", "HOPSWORKS_HOST"):
        monkeypatch.setenv(name, SECRET)

    decide(store, 12.0)

    for path in store.versions["karachi_aqi"][1].iterdir():
        assert SECRET.encode() not in path.read_bytes()

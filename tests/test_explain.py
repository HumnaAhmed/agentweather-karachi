import numpy as np
import pandas as pd
import pytest

pytest.importorskip("shap")  # only installed with the explain group
pytest.importorskip("lime")
keras = pytest.importorskip("keras")

from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor  # noqa: E402
from sklearn.linear_model import Ridge  # noqa: E402
from sklearn.pipeline import make_pipeline  # noqa: E402
from sklearn.preprocessing import StandardScaler  # noqa: E402

from agentweather import logstore  # noqa: E402
from agentweather.config import TARGET_COLUMNS  # noqa: E402
from agentweather.explain import compute, methods, table  # noqa: E402
from agentweather.hurdle import FittedHurdle  # noqa: E402
from agentweather.lstm import INPUT_NAMES, FittedLstm  # noqa: E402
from agentweather.models_ml import FittedModel  # noqa: E402
from agentweather.predictors import LstmPredictor, RowPredictor  # noqa: E402

FEATURES = ["a", "b", "c", "d"]
NOW = 1_800_000_000


@pytest.fixture(autouse=True)
def fast_lime(monkeypatch):
    monkeypatch.setattr(methods, "LIME_SAMPLES", 400)


def frame(hours=900, seed=0):
    rng = np.random.default_rng(seed)
    times = pd.date_range("2026-10-01", periods=hours, freq="h", tz="UTC")
    data = {name: rng.normal(size=hours) for name in FEATURES}
    data |= {name: rng.normal(50, 5, hours) for name in (*TARGET_COLUMNS, "pm2_5_ug_m3", "pm10_ug_m3")}
    data["wind_dir"] = rng.uniform(0, 360, hours)
    data |= {f"target_{name}": rng.normal(50, 5, hours) for name in TARGET_COLUMNS}
    return pd.DataFrame({"timestamp_utc": times, **data})


def by_method(rows):
    return {m: [r for r in rows if r["method"] == m] for m in {r["method"] for r in rows}}


def row_model(family, column="temperature_c", estimators=1):
    data = frame()
    y = 3 * data["a"] + 0.1 * data["b"]
    fitted = []
    for _ in range(estimators):
        model = (make_pipeline(StandardScaler(), Ridge(alpha=1.0)) if family == "ridge"
                 else RandomForestRegressor(n_estimators=8, max_depth=4, random_state=0))
        fitted.append(model.fit(data[FEATURES], y))
    return RowPredictor(column, family, FittedModel(family, column, {}, FEATURES, fitted))


@pytest.mark.parametrize("family", ["random_forest", "ridge"])
def test_tree_and_linear_models_get_global_shap_and_local_lime(family):
    rows = compute.explain_champion("temperature_c", row_model(family), 3, frame(), NOW)
    groups = by_method(rows)
    assert set(groups) == {"shap", "lime"}
    shap_rows = sorted(groups["shap"], key=lambda r: r["rank"])
    assert shap_rows[0]["feature"] == "a" and len(shap_rows) == 4
    assert shap_rows[0]["scope"] == "global" and shap_rows[0]["unit"] == "C"
    assert shap_rows[0]["sample_size"] == 168 and shap_rows[0]["fit_score"] is None
    local = groups["lime"][0]
    assert local["scope"] == "local" and local["sample_size"] == 1 and 0 <= local["fit_score"] <= 1
    assert {r["model_version"] for r in rows} == {3}
    logstore.to_frame(table.NAME, rows)


def test_a_rerun_gives_the_same_ids_and_values():
    first = compute.explain_champion("temperature_c", row_model("random_forest"), 1, frame(), NOW)
    second = compute.explain_champion("temperature_c", row_model("random_forest"), 1, frame(), NOW + 99)
    assert [r["event_id"] for r in first] == [r["event_id"] for r in second]
    assert len({r["event_id"] for r in first}) == len(first)
    assert [r["importance"] for r in first] == [r["importance"] for r in second]


def test_wind_dir_from_two_estimators_is_sin_cos_with_two_lime_rows():
    rows = compute.explain_champion("wind_dir", row_model("random_forest", "wind_dir", 2), 1, frame(), NOW)
    groups = by_method(rows)
    assert set(groups) == {"shap", "lime_sin", "lime_cos"}
    assert {r["unit"] for r in rows} == {"sin/cos"}


def test_hurdle_model_is_explained_as_probability_and_amount():
    data = frame()
    wet = (data["a"] > 0.3).to_numpy()
    amount = np.where(wet, 2 * data["b"].abs() + 1, 0.0)
    classifier = RandomForestClassifier(n_estimators=8, max_depth=4, random_state=0).fit(data[FEATURES], wet)
    regressor = RandomForestRegressor(n_estimators=8, max_depth=4, random_state=0).fit(
        data[FEATURES][wet], amount[wet])
    hurdle = FittedHurdle({}, 0.5, FEATURES, classifier, regressor)
    rows = compute.explain_champion("precip_mm", RowPredictor("precip_mm", "hurdle_rf", hurdle), 1, data, NOW)
    groups = by_method(rows)
    assert set(groups) == {"shap_wet_probability", "shap_wet_amount", "lime_wet_probability"}
    assert groups["shap_wet_probability"][0]["unit"] == "probability"
    assert groups["shap_wet_amount"][0]["unit"] == "mm"
    top = min(groups["shap_wet_probability"], key=lambda r: r["rank"])
    assert top["feature"] == "a" and groups["lime_wet_probability"][0]["fit_score"] is not None


def lstm_predictor(target_std=1.0, lookback=6):
    keras.utils.set_random_seed(0)
    network = keras.Sequential([keras.layers.Input((lookback, len(INPUT_NAMES))),
                                keras.layers.LSTM(4), keras.layers.Dense(9)])
    fit = FittedLstm(network, np.zeros(15), np.full(15, 5.0), np.zeros(9), np.full(9, target_std),
                     lookback, {})
    return LstmPredictor("aqi", fit)


def test_lstm_shap_is_per_input_feature_in_real_units():
    one = compute.explain_champion("aqi", lstm_predictor(1.0), 1, frame(), NOW)
    two = compute.explain_champion("aqi", lstm_predictor(2.0), 1, frame(), NOW)
    shap_one = {r["feature"]: r["importance"] for r in one if r["method"] == "shap"}
    shap_two = {r["feature"]: r["importance"] for r in two if r["method"] == "shap"}
    assert list(shap_one) and set(shap_one) == set(INPUT_NAMES)
    assert all(shap_two[k] == pytest.approx(2 * shap_one[k], rel=1e-6) for k in shap_one)
    lime = [r for r in one if r["method"] == "lime"]
    assert len(lime) == len(INPUT_NAMES) and lime[0]["unit"] == "US AQI"


def test_when_shap_fails_the_fallback_is_named_permutation_importance(monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("no gradients")

    monkeypatch.setattr(methods, "lstm_shap", broken)
    rows = compute.explain_champion("aqi", lstm_predictor(), 1, frame(), NOW)
    methods_found = {r["method"] for r in rows}
    assert "permutation_importance" in methods_found and "shap" not in methods_found
    assert all(r["unit"].startswith("RMSE") for r in rows if r["method"] == "permutation_importance")


def test_a_family_without_a_model_gives_no_rows():
    class Baseline:
        family = "baseline"

    assert compute.explain_champion("aqi", Baseline(), 1, frame(), NOW) == []

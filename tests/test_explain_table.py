import pytest

from agentweather import logstore
from agentweather.config import TARGET_COLUMNS
from agentweather.explain import table
from tests.test_logstore import FakeGroup

ORIGIN = 1797912000


def test_table_is_bigint_keyed_and_registered():
    spec = logstore.TABLES[table.NAME]
    assert spec.key == "event_id" and spec.columns["event_id"] == "bigint"
    assert spec.columns["created_at"] == "bigint" and spec.order_by == "created_at"
    assert "timestamp" not in spec.columns.values()
    assert {"fit_score", "unit", "method", "scope", "rank", "origin_time", "sample_size"} <= set(spec.columns)


def test_ids_are_unique_deterministic_and_exact_floats():
    ids = {table.event_id(ORIGIN, m, method, f)
           for m in TARGET_COLUMNS for method in table.METHODS for f in (0, 1, 95, 999)}
    assert len(ids) == 8 * len(table.METHODS) * 4
    assert table.event_id(ORIGIN, "aqi", "shap", 3) == table.event_id(ORIGIN, "aqi", "shap", 3)
    assert max(ids) < 2**53 and min(ids) > 1
    assert table.event_id(ORIGIN + 3600, "aqi", "shap", 3) not in ids
    with pytest.raises(ValueError):
        table.event_id(ORIGIN, "aqi", "shap", 1000)


def test_rows_are_ranked_by_absolute_importance_and_fit_the_table():
    rows = table.rows_for(
        created_at=5, origin_epoch=ORIGIN, metric="aqi", model_name="karachi_aqi",
        model_version=2, method="lime", unit="US AQI", values={"a": 0.1, "b": -3.0, "c": 1.0},
        feature_names=["a", "b", "c"], sample_size=1, fit_score=0.5, keep=2)
    assert [(r["feature"], r["rank"]) for r in rows] == [("b", 1), ("c", 2)]
    assert rows[0]["importance"] == -3.0 and rows[0]["scope"] == "local"
    frame = logstore.to_frame(table.NAME, rows)
    assert list(frame.columns) == list(logstore.TABLES[table.NAME].columns)


def test_rows_reach_the_group_with_bigint_ids_and_a_rerun_reuses_them():
    def make():
        return table.rows_for(
            created_at=5, origin_epoch=ORIGIN, metric="aqi", model_name="m", model_version=1,
            method="shap", unit="US AQI", values={"a": 1.0, "b": 2.0}, feature_names=["a", "b"],
            sample_size=168)

    group = FakeGroup(table.NAME)
    assert logstore.write_rows(table.NAME, make(), group=group)
    assert logstore.write_rows(table.NAME, make(), group=group)
    first, second = (g[0] for g in group.inserted)
    assert list(first["event_id"]) == list(second["event_id"])
    assert first["event_id"].dtype == "Int64" and first["fit_score"].isna().all()

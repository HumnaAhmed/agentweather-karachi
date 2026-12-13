from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from hopsworks_common.core.type_systems import _convert_pandas_dtype_to_offline_type
import pyarrow as pa

from agentweather.sources._common import TIME_COLUMN
from agentweather.store import (
    prepare_feature_group_rows,
    to_stored_schema,
    upsert_rows,
)


def test_prepare_feature_group_rows_adds_city_and_normalizes_utc():
    source = pd.DataFrame(
        {
            TIME_COLUMN: [
                "2026-12-10T03:00:00+02:00",
                "2026-12-10T00:00:00Z",
            ],
            "temperature_c": [2.0, 1.0],
        }
    )

    result = prepare_feature_group_rows(source)

    assert result[TIME_COLUMN].tolist() == list(
        pd.to_datetime(
            ["2026-12-10T00:00:00Z", "2026-12-10T01:00:00Z"],
            utc=True,
        )
    )
    assert result["city"].tolist() == ["Karachi", "Karachi"]
    assert result["temperature_c"].tolist() == [1.0, 2.0]


def test_prepare_feature_group_rows_rejects_duplicate_hours():
    source = pd.DataFrame(
        {
            TIME_COLUMN: [
                "2026-12-10T00:00:00Z",
                "2026-12-10T00:00:00Z",
            ],
        }
    )

    with pytest.raises(ValueError, match="duplicate timestamps"):
        prepare_feature_group_rows(source)


def test_upsert_rows_requests_upsert_for_existing_hours():
    class FakeFeatureGroup:
        features = []

        def __init__(self):
            self.inserted = None

        def insert(self, frame, **options):
            self.inserted = (frame, options)

    feature_group = FakeFeatureGroup()
    rows = pd.DataFrame({TIME_COLUMN: pd.to_datetime(["2026-12-10T00:00:00Z"])})

    upsert_rows(feature_group, rows)

    inserted_rows, options = feature_group.inserted
    pd.testing.assert_frame_equal(inserted_rows, to_stored_schema(rows))
    assert options == {"operation": "upsert", "wait": True}


def _frame():
    return pd.DataFrame(
        {
            TIME_COLUMN: pd.to_datetime(
                ["2026-12-10T00:00:00Z", "2026-12-10T01:00:00Z"]
            ).astype("datetime64[ns, UTC]"),
            "humidity_pct": [37, 40],
            "wind_dir": [359.7, 26.0],
            "hour": [0, 1],
            "aqi_imputed": np.array([False, True], dtype=object),
            "target_aqi": [None, None],
            "city": ["Karachi", "Karachi"],
        }
    )


def test_to_stored_schema_derives_epoch_seconds_and_casts_new_group_types():
    result = to_stored_schema(_frame())

    assert result["ts_epoch"].tolist() == [1796860800, 1796864400]
    assert result["wind_dir"].tolist() == [0, 26]
    schema = pa.Schema.from_pandas(result, preserve_index=False)
    assert {
        name: _convert_pandas_dtype_to_offline_type(schema.field(name).type)
        for name in schema.names
    } == {
        TIME_COLUMN: "timestamp",
        "humidity_pct": "double",
        "wind_dir": "bigint",
        "hour": "int",
        "aqi_imputed": "boolean",
        "target_aqi": "double",
        "city": "string",
        "ts_epoch": "bigint",
    }


def test_to_stored_schema_follows_stored_types_and_column_order():
    stored = [
        SimpleNamespace(name=name, type=offline_type)
        for name, offline_type in (
            ("ts_epoch", "bigint"),
            ("city", "string"),
            (TIME_COLUMN, "timestamp"),
            ("target_aqi", "double"),
            ("aqi_imputed", "boolean"),
            ("hour", "bigint"),
            ("wind_dir", "double"),
            ("humidity_pct", "bigint"),
        )
    ]

    result = to_stored_schema(_frame(), stored)

    assert list(result.columns) == [feature.name for feature in stored]
    assert str(result["hour"].dtype) == "Int64"
    assert str(result["humidity_pct"].dtype) == "Int64"
    assert result["wind_dir"].dtype == "float64"
    assert result["target_aqi"].isna().all()
    assert to_stored_schema(result, stored).equals(result)


def test_to_stored_schema_rejects_a_column_mismatch():
    stored = [SimpleNamespace(name=TIME_COLUMN, type="timestamp")]

    with pytest.raises(ValueError, match="stored schema"):
        to_stored_schema(_frame(), stored)

import pandas as pd
import pytest

from agentweather.sources._common import TIME_COLUMN
from agentweather.store import prepare_feature_group_rows, upsert_rows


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
        def __init__(self):
            self.inserted = None

        def insert(self, frame, **options):
            self.inserted = (frame, options)

    feature_group = FakeFeatureGroup()
    rows = pd.DataFrame({TIME_COLUMN: pd.to_datetime(["2026-12-10T00:00:00Z"])})

    upsert_rows(feature_group, rows)

    inserted_rows, options = feature_group.inserted
    pd.testing.assert_frame_equal(inserted_rows, rows)
    assert options == {"operation": "upsert", "wait": True}

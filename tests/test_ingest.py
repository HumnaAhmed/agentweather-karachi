import json
from pathlib import Path

import pandas as pd

from agentweather.config import TARGET_COLUMNS
from agentweather.ingest import main, prepare_ingestion_batch, run_ingestion
from agentweather.sources import open_meteo
from agentweather.sources._common import TIME_COLUMN, empty_frame


FIXTURES = Path(__file__).parent / "fixtures"


class FakeFeatureGroup:
    features = []

    def __init__(self):
        self.rows = {}

    def insert(self, frame, **options):
        assert options == {"operation": "upsert", "wait": True}
        for row in frame.to_dict("records"):
            self.rows[row[TIME_COLUMN]] = row


def fixture_history(monkeypatch, now):
    weather = json.loads(
        (FIXTURES / "open_meteo_weather.json").read_text(encoding="utf-8")
    )
    air_quality = json.loads(
        (FIXTURES / "open_meteo_air_quality.json").read_text(encoding="utf-8")
    )

    def fake_get_json(source, url, params):
        return weather if url == open_meteo.WEATHER_URL else air_quality

    monkeypatch.setattr(open_meteo, "get_json", fake_get_json)
    sample = open_meteo.fetch_open_meteo_recent()
    history = pd.concat([sample] * 36, ignore_index=True)
    history[TIME_COLUMN] = pd.date_range(end=now, periods=72, freq="h")
    history["precip_mm"] = 0.0
    return history


def test_clean_current_hour_is_kept_and_forecast_targets_are_empty(monkeypatch):
    now = pd.Timestamp("2026-12-12T12:00:00Z")
    source = fixture_history(monkeypatch, now)
    observation_group = FakeFeatureGroup()
    feature_group = FakeFeatureGroup()

    run_ingestion(
        fetcher=lambda: source,
        feature_groups=(observation_group, feature_group),
        now=now,
        sleep=lambda _: None,
    )

    assert len(observation_group.rows) == 48
    assert len(feature_group.rows) == 48
    assert now in observation_group.rows
    assert feature_group.rows[now]["is_forecast_row"]
    assert all(
        pd.isna(feature_group.rows[now][f"target_{column}"])
        for column in TARGET_COLUMNS
    )
    assert not feature_group.rows[now - pd.Timedelta(hours=24)]["is_forecast_row"]


def test_missing_hour_is_filled_by_the_documented_imputation(monkeypatch):
    now = pd.Timestamp("2026-12-12T12:00:00Z")
    source = fixture_history(monkeypatch, now).drop(index=62)

    observations, _, _ = prepare_ingestion_batch(source, now)

    missing_hour = now - pd.Timedelta(hours=9)
    row = observations.loc[observations[TIME_COLUMN] == missing_hour].iloc[0]
    assert row["temperature_c_imputed"]
    assert pd.notna(row["temperature_c"])


def test_second_run_upserts_existing_hours_without_duplicates(monkeypatch):
    now = pd.Timestamp("2026-12-12T12:00:00Z")
    source = fixture_history(monkeypatch, now)
    changed_source = source.copy()
    changed_hour = now - pd.Timedelta(hours=10)
    changed_source.loc[
        changed_source[TIME_COLUMN] == changed_hour,
        "temperature_c",
    ] += 5
    observation_group = FakeFeatureGroup()
    feature_group = FakeFeatureGroup()
    groups = (observation_group, feature_group)

    run_ingestion(
        fetcher=lambda: source,
        feature_groups=groups,
        now=now,
        sleep=lambda _: None,
    )
    original_value = observation_group.rows[changed_hour]["temperature_c"]
    run_ingestion(
        fetcher=lambda: changed_source,
        feature_groups=groups,
        now=now,
        sleep=lambda _: None,
    )

    assert len(observation_group.rows) == 48
    assert len(feature_group.rows) == 48
    assert observation_group.rows[changed_hour]["temperature_c"] == original_value + 5


def test_source_failure_retries_then_returns_nonzero(caplog):
    calls = []

    def failed_source():
        calls.append(True)
        return empty_frame()

    result = main(
        fetcher=failed_source,
        feature_groups=(FakeFeatureGroup(), FakeFeatureGroup()),
        now=pd.Timestamp("2026-12-12T12:00:00Z"),
        sleep=lambda _: None,
    )

    assert result == 1
    assert len(calls) == 2
    assert "Open-Meteo source failed after 2 attempts" in caplog.text

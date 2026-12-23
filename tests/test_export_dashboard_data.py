"""The snapshot exporter and the backend that reads its files, with made-up loaders."""

import json

import pandas as pd
import pytest

from agentweather import dashboard_data as data
from agentweather import eda
from scripts import export_dashboard_data as exporter


NOW = pd.Timestamp("2026-12-20 12:00", tz="UTC")


def sample_loaders(**changes):
    def loader(name):
        return lambda: data.conform(data.sample_frame(name, NOW), name, data.FEATURE_STORE)

    loaders = {name: loader(name) for name in exporter.LOADERS}
    loaders.update(changes)
    return loaders


def use_snapshot(monkeypatch, location):
    monkeypatch.setenv(data.BACKEND_VARIABLE, data.SNAPSHOT)
    monkeypatch.setenv(data.SNAPSHOT_VARIABLE, str(location))


def test_a_snapshot_reads_back_as_it_was_written(tmp_path, monkeypatch):
    tables = exporter.read_tables(sample_loaders())
    manifest = exporter.export(tmp_path, sample_loaders(), NOW)
    use_snapshot(monkeypatch, tmp_path)

    assert data.load_manifest() == manifest
    assert manifest["exported_at"] == "2026-12-20T12:00:00+00:00"
    for name, written in tables.items():
        read = data._load(name, data.SNAPSHOT)
        assert "problem" not in read.attrs and "missing" not in read.attrs, name
        assert manifest["rows"][name] == len(read) == len(written), name
        pd.testing.assert_frame_equal(
            read, written.reset_index(drop=True), check_dtype=False, check_exact=True
        )
    drift = data.load_drift_events()
    assert drift["triggered"].dtype == "boolean" and "none" in set(drift["action"])


def test_old_rows_are_left_out_but_not_everything():
    def frame(days):
        return pd.DataFrame({"created_at": [NOW - pd.Timedelta(days=d) for d in days]})

    assert len(exporter.trim("alerts", frame([0, 6, 8]))) == 2
    # Old rows stay while they are among the newest shown in a table.
    assert len(exporter.trim("failed_calls", frame([0] + [30] * 80))) == exporter.SHOWN_ROWS
    drift = frame([0, 40, 40]).assign(triggered=pd.array([False, True, False], dtype="boolean"))
    assert exporter.trim("drift_events", drift)["triggered"].tolist() == [False, True]


@pytest.mark.parametrize("secret", [
    "key gsk_abc123", "Authorization: Bearer abc", "token a1B2c3D4e5F6g7H8i9J0k1L2m3",
])
def test_anything_like_a_secret_stops_the_export(tmp_path, secret):
    def leaking():
        frame = data.sample_frame("failed_calls", NOW).assign(error=secret)
        return data.conform(frame, "failed_calls", data.FEATURE_STORE)

    with pytest.raises(exporter.ExportRefused) as refused:
        exporter.export(tmp_path / "out", sample_loaders(failed_calls=leaking), NOW)
    assert "failed_calls.error" in str(refused.value) and secret not in str(refused.value)
    assert not (tmp_path / "out").exists()


def test_ordinary_names_are_not_taken_for_secrets():
    table = pd.DataFrame({"feature": [
        "european_aqi_pm2_5_rolling_mean_24h", "karachi_temperature_c", "llama-3.3-70b-versatile",
    ]})
    assert exporter.find_secrets({"explanations": table}) == []


def test_a_failed_read_or_a_large_export_is_refused(tmp_path, monkeypatch):
    def broken():
        frame = data.conform(None, "alerts", data.FEATURE_STORE)
        frame.attrs["problem"] = "ConnectionError"
        return frame

    with pytest.raises(exporter.ExportRefused, match="ConnectionError"):
        exporter.export(tmp_path, sample_loaders(alerts=broken), NOW)
    monkeypatch.setattr(exporter, "MAX_TOTAL_BYTES", 100)
    with pytest.raises(exporter.ExportRefused, match="over the limit"):
        exporter.export(tmp_path, sample_loaders(), NOW)
    assert not list(tmp_path.iterdir())


def test_a_missing_file_is_an_error_not_sample_data(tmp_path, monkeypatch):
    use_snapshot(monkeypatch, tmp_path)
    frame = data.load_forecast()
    assert frame.empty and frame.attrs["source"] == data.SNAPSHOT
    assert frame.attrs["problem"] == "could not fetch forecast.csv: FileNotFoundError"
    with pytest.raises(FileNotFoundError):
        data.load_manifest()

    monkeypatch.delenv(data.SNAPSHOT_VARIABLE)
    assert data.SNAPSHOT_VARIABLE in data.load_alerts().attrs["problem"]


def test_files_are_fetched_from_a_web_address(tmp_path, monkeypatch):
    asked = []

    def urlopen(address, timeout):
        asked.append(address)
        raise OSError("offline")

    monkeypatch.setattr(data.urllib.request, "urlopen", urlopen)
    use_snapshot(monkeypatch, "https://example.invalid/data/")
    assert "could not fetch" in data.load_alerts().attrs["problem"]
    assert asked == ["https://example.invalid/data/alerts.csv"]


def test_categories_match_the_report():
    assert data.AQI_CATEGORIES == eda.AQI_CATEGORIES
    assert data.UV_CATEGORIES == eda.UV_CATEGORIES


def test_manifest_is_valid_json(tmp_path):
    exporter.export(tmp_path, sample_loaders(), NOW)
    manifest = json.loads((tmp_path / data.MANIFEST).read_text(encoding="utf-8"))
    assert set(manifest["bytes"]) == {f"{name}.csv" for name in manifest["rows"]}

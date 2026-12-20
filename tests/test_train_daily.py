from types import SimpleNamespace

import pandas as pd
import pytest

from agentweather.registry import Decision
from scripts import train_daily


NOW = pd.Timestamp("2026-12-20 18:00", tz="UTC")


def features(hours_old):
    newest = NOW - pd.Timedelta(hours=hours_old)
    return pd.DataFrame({"timestamp_utc": [newest - pd.Timedelta(hours=1), newest]})


def test_data_six_hours_old_is_accepted():
    train_daily.check_freshness(features(6), NOW)


@pytest.mark.parametrize("frame", [features(7), features(0).iloc[:0]])
def test_old_or_missing_data_stops_the_run(frame):
    with pytest.raises(SystemExit, match="Stale data.*Nothing was trained"):
        train_daily.check_freshness(frame, NOW)


def test_nothing_is_trained_on_stale_data(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("trained or opened the registry")

    monkeypatch.setattr("sys.argv", ["train_daily.py"])
    monkeypatch.setattr(train_daily.training, "read_features", lambda: features(24 * 365))
    monkeypatch.setattr(train_daily.training, "train_candidates", fail)
    monkeypatch.setattr(train_daily, "HopsworksModelStore", fail)

    with pytest.raises(SystemExit, match="Stale data"):
        train_daily.main()


def example_run():
    window = SimpleNamespace(train=range(15000), validation=range(2496), wet_rows=54, days=104)
    return SimpleNamespace(windows={"precip_mm": window})


def example_decision():
    return Decision(
        "precip_mm", 1, "hurdle_rf", 0.0511, "ridge", 0.0595, "kept",
        "RMSE not lower by 2%", 1, None, 2496, 54,
    )


def test_the_summary_has_the_table_and_the_row_counts():
    text = train_daily.summary_text(example_run(), [example_decision()], NOW, dry_run=False)

    assert "Newest feature row: 2026-12-20 18:00 UTC." in text
    assert "validation rows 2,496, wet rows 54 (precip_mm)" in text
    assert "| `precip_mm` | 2496 | 54 | v1 hurdle_rf | 0.0511 | ridge | 0.0595 | kept |" in text
    assert "dry run" not in text


def test_the_summary_is_appended_only_on_github(tmp_path, monkeypatch):
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    train_daily.write_summary("lost")
    path = tmp_path / "summary.md"
    path.write_text("before\n", encoding="utf-8")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(path))

    train_daily.write_summary("after\n")

    assert path.read_text(encoding="utf-8") == "before\nafter\n"

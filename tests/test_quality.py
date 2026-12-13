import pandas as pd
import pytest

from agentweather.alignment import align_hourly
from agentweather.imputation import impute_missing
from agentweather.quality import quality_report
from agentweather.sources._common import TIME_COLUMN


def test_quality_report_shows_missing_shares_and_imputed_counts(capsys):
    source = pd.DataFrame(
        {
            TIME_COLUMN: [
                "2026-12-10T12:00:00Z",
                "2026-12-10T14:00:00Z",
            ],
            "temperature_c": [20.0, 22.0],
        }
    )
    aligned = align_hourly(source)
    imputed = impute_missing(aligned)

    report = quality_report(aligned, imputed)

    assert "- Rows before imputation: 3." in report
    assert "- Rows after imputation: 3." in report
    assert "| `temperature_c` | 33.33% | 0.00% | 1 |" in report
    assert "| `wind_dir_sin` | N/A | 100.00% | 0 |" in report
    assert "Data quality report" in capsys.readouterr().out


def test_quality_report_rejects_misaligned_timestamps():
    before = pd.DataFrame(
        {TIME_COLUMN: pd.to_datetime(["2026-12-10T12:00:00Z"])}
    )
    after = pd.DataFrame(
        {TIME_COLUMN: pd.to_datetime(["2026-12-10T13:00:00Z"])}
    )

    with pytest.raises(ValueError, match="identical aligned timestamps"):
        quality_report(before, after)


def test_rerunning_the_report_keeps_the_continuity_section(tmp_path):
    from agentweather.sources import open_meteo
    from scripts.data_quality import run_data_quality

    times = pd.date_range("2026-01-01", periods=30, freq="h", tz="UTC")
    for name, fields in (
        ("weather", open_meteo.WEATHER_FIELDS),
        ("air_quality", open_meteo.AIR_QUALITY_FIELDS),
    ):
        frame = pd.DataFrame({"timestamp_utc": times})
        for column in fields.values():
            frame[column] = 1.0
        frame.to_csv(tmp_path / f"karachi_{name}_2_years.csv", index=False)
    report_path = tmp_path / "report.md"
    report_path.write_text("old\n\n## Feature store continuity\n\nkept\n", encoding="utf-8")

    report = run_data_quality(tmp_path, report_path)

    assert report.endswith("## Feature store continuity\n\nkept\n")
    assert "old" not in report

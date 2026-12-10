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

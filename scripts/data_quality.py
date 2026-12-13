from pathlib import Path

import pandas as pd

from agentweather.alignment import align_hourly
from agentweather.imputation import impute_missing
from agentweather.quality import quality_report
from agentweather.sources import open_meteo
from agentweather.sources._common import TIME_COLUMN


ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
REPORT_PATH = ROOT / "docs" / "data_quality.md"
# Written by hand from scripts/check_continuity.py output; kept on regeneration.
CONTINUITY_HEADING = "## Feature store continuity"


def run_data_quality(
    raw_dir: Path = RAW_DIR,
    report_path: Path = REPORT_PATH,
) -> str:
    weather_path = raw_dir / "karachi_weather_2_years.csv"
    air_quality_path = raw_dir / "karachi_air_quality_2_years.csv"
    weather = pd.read_csv(weather_path, parse_dates=[TIME_COLUMN])
    air_quality = pd.read_csv(air_quality_path, parse_dates=[TIME_COLUMN])

    weather_columns = [TIME_COLUMN, *open_meteo.WEATHER_FIELDS.values()]
    air_quality_columns = [TIME_COLUMN, *open_meteo.AIR_QUALITY_FIELDS.values()]
    combined = weather[weather_columns].merge(
        air_quality[air_quality_columns],
        on=TIME_COLUMN,
        how="outer",
        validate="one_to_one",
    )
    aligned = align_hourly(combined)
    imputed = impute_missing(aligned)
    report = quality_report(aligned, imputed)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    if report_path.exists():
        _, heading, section = report_path.read_text(encoding="utf-8").partition(
            CONTINUITY_HEADING
        )
        if heading:
            report = f"{report.rstrip()}\n\n{heading}{section}"
    report_path.write_text(report, encoding="utf-8")
    return report


if __name__ == "__main__":
    run_data_quality()

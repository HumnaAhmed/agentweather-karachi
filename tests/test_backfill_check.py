from datetime import date
from pathlib import Path

from scripts.backfill_check import date_chunks, run_backfill_check


def test_date_chunks_are_consecutive_and_at_most_fourteen_days():
    chunks = list(date_chunks(date(2026, 1, 1), date(2026, 1, 31)))

    assert chunks == [
        (date(2026, 1, 1), date(2026, 1, 14)),
        (date(2026, 1, 15), date(2026, 1, 28)),
        (date(2026, 1, 29), date(2026, 1, 31)),
    ]


def test_backfill_stops_and_reports_http_429(tmp_path, capsys):
    class TooManyRequests:
        status_code = 429
        ok = False

    calls = []

    def fake_get(url, **kwargs):
        calls.append(url)
        return TooManyRequests()

    report = run_backfill_check(
        today=date(2026, 12, 10),
        output_dir=tmp_path / "raw",
        report_path=tmp_path / "docs" / "backfill_report.md",
        getter=fake_get,
        sleep=lambda _delay: None,
    )

    assert len(calls) == 1
    assert "HTTP 429 rate limit" in report
    assert "Plan upgrade indication observed: **no**." in report
    assert (tmp_path / "docs" / "backfill_report.md").read_text(
        encoding="utf-8"
    ) == report
    assert "Backfill feasibility report" in capsys.readouterr().out


def test_readme_has_source_credit_aqi_scale_and_verified_window():
    readme = (
        Path(__file__).resolve().parents[1] / "README.md"
    ).read_text(encoding="utf-8")

    assert "Karachi, Pakistan, using Open-Meteo as its single data source" in readme
    assert "[Open-Meteo.com](https://open-meteo.com/en/licence)" in readme
    assert "US EPA AQI (`us_aqi`)" in readme
    assert "from 0\nto 500" in readme
    assert "10 December 2024 (two years; checked 10 December 2026)" in readme

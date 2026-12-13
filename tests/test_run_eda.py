from scripts.run_eda import baseline_mae


def test_baseline_mae_reads_the_report_table():
    text = "| Target | Validation rows | RMSE | MAE | R2 |\n|---|---:|---:|---:|---:|\n| `aqi` | 3,485 | 18.4202 | 12.4887 | 0.1104 |\n"

    assert baseline_mae(text) == {"aqi": 12.4887}

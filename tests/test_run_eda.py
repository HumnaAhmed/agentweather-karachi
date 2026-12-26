import pandas as pd

from agentweather.sources._common import TIME_COLUMN
from scripts.run_eda import BASELINE_END, naive_scores


def test_naive_scores_forecast_24_hours_ahead_with_the_value_at_t():
    times = pd.date_range(end=BASELINE_END + pd.Timedelta(hours=5), periods=96, freq="h")
    # Rising by 1 an hour: value-now is off by 24, the old 48-hour lag by 48.
    values = [float(hour) for hour in range(96)]
    # Hours after BASELINE_END must not be scored.
    values[-5:] = [1000.0] * 5
    frame = pd.DataFrame({TIME_COLUMN: times, "aqi": values})

    assert naive_scores(frame, "aqi", times[0])["mae"] == 24.0

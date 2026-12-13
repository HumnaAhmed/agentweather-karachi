import pandas as pd

from scripts.backfill_gap import window


def test_window_covers_every_hour_from_start_plus_warmup():
    start = pd.Timestamp("2026-12-09T00:00:00Z")
    now = pd.Timestamp("2026-12-13T18:30:00Z")

    past_days, history_hours, upsert_hours = window(start, now)

    assert upsert_hours == 4 * 24 + 19
    assert history_hours == upsert_hours + 24
    assert past_days * 24 >= history_hours

import argparse
import logging
import math
from datetime import datetime, timezone
from functools import partial

import pandas as pd

from agentweather.ingest import IngestionError, run_ingestion
from agentweather.sources import open_meteo


WARMUP_HOURS = 24


def window(start: pd.Timestamp, now: pd.Timestamp) -> tuple[int, int, int]:
    """Return past_days, history_hours and upsert_hours to rewrite from start."""
    upsert_hours = int((now.floor("h") - start) / pd.Timedelta(hours=1)) + 1
    if upsert_hours < 1:
        raise ValueError("start must not be in the future.")
    history_hours = upsert_hours + WARMUP_HOURS
    return math.ceil(history_hours / 24) + 1, history_hours, upsert_hours


def main() -> int:
    parser = argparse.ArgumentParser(description="Rewrite hours from a UTC date to now.")
    parser.add_argument("start", help="first UTC date to rewrite, YYYY-MM-DD")
    start = pd.Timestamp(parser.parse_args().start, tz="UTC")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    now = pd.Timestamp(datetime.now(timezone.utc))
    past_days, history_hours, upsert_hours = window(start, now)
    try:
        run_ingestion(
            fetcher=partial(open_meteo.fetch_open_meteo_recent, past_days=past_days),
            now=now,
            history_hours=history_hours,
            upsert_hours=upsert_hours,
        )
    except IngestionError as error:
        logging.error("%s", error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

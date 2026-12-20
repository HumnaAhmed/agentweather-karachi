"""Percentiles of Karachi's history behind the thresholds in agentweather/alerts.py.

Reads the local copy of karachi_features (--refresh reads the Feature Store).
Heat, cold and wind use each local day's peak; rain uses the wet hours.
"""

import argparse

from agentweather.config import TIMEZONE
from agentweather.sources._common import TIME_COLUMN
from agentweather.store import load_features


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true")
    frame = load_features(refresh=parser.parse_args().refresh)

    day = frame[TIME_COLUMN].dt.tz_convert(TIMEZONE).dt.date
    days = frame.groupby(day).filter(lambda rows: len(rows) == 24)
    daily = days.groupby(day.loc[days.index])
    wet = frame.loc[frame["precip_mm"] > 0]

    print(f"Rows {len(frame)}, {frame[TIME_COLUMN].min():%Y-%m-%d} to "
          f"{frame[TIME_COLUMN].max():%Y-%m-%d} UTC, {daily.ngroups} complete local days, "
          f"{len(wet)} wet hours.")
    for label, values, levels in (
        ("Daily maximum temperature (C)", daily["temperature_c"].max(), (0.90, 0.95, 0.99)),
        ("Daily minimum temperature (C)", daily["temperature_c"].min(), (0.10, 0.05, 0.01)),
        ("Daily maximum wind speed (m/s)", daily["wind_speed"].max(), (0.90, 0.95, 0.99)),
        ("Rain in a wet hour (mm)", wet["precip_mm"], (0.95, 0.99, 0.999)),
        ("Rain probability in a wet hour (%)", wet["precip_prob"], (0.25, 0.50, 0.75)),
        ("Rain probability when 1 mm or more fell (%)",
         wet.loc[wet["precip_mm"] >= 1, "precip_prob"], (0.25, 0.50, 0.75)),
    ):
        found = ", ".join(f"p{level * 100:g}={values.quantile(level):.2f}" for level in levels)
        print(f"{label}: {found}")


if __name__ == "__main__":
    main()

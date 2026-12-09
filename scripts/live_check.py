import os

from agentweather.sources.aqicn import fetch_aqicn
from agentweather.sources.open_meteo import fetch_open_meteo
from agentweather.sources.openweather import fetch_openweather


def _check_source(name, fetcher, secret_name=None):
    if secret_name and not os.environ.get(secret_name):
        print(f"Skipped {name}: {secret_name} is not set.")
        return

    frame = fetcher()
    print(f"{name}: {len(frame)} rows; columns={list(frame.columns)}")


def main():
    _check_source("OpenWeather", fetch_openweather, "OPENWEATHER_API_KEY")
    _check_source("AQICN", fetch_aqicn, "AQICN_API_TOKEN")
    _check_source("Open-Meteo", fetch_open_meteo)


if __name__ == "__main__":
    main()

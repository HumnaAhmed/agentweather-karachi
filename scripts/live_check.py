from agentweather.sources.open_meteo import fetch_open_meteo


def main():
    name = "Open-Meteo"
    fetcher = fetch_open_meteo
    frame = fetcher()
    print(f"{name}: {len(frame)} rows; columns={list(frame.columns)}")


if __name__ == "__main__":
    main()

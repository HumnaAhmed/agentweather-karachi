import os


CITY_NAME = "Karachi"
LATITUDE = 24.8607
LONGITUDE = 67.0011
TIMEZONE = "Asia/Karachi"

TARGET_COLUMNS = (
    "aqi",
    "temperature_c",
    "precip_mm",
    "precip_prob",
    "humidity_pct",
    "uv_index",
    "wind_speed",
    "wind_dir",
)


def get_secret(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"Environment variable {name} is not set.")
    return value

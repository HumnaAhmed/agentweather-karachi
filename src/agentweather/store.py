import os

import hopsworks
import pandas as pd
from dotenv import load_dotenv

from agentweather.config import CITY_NAME
from agentweather.sources._common import TIME_COLUMN


load_dotenv()

OBSERVATIONS_GROUP = "karachi_observations"
FEATURES_GROUP = "karachi_features"


class HopsworksConfigurationError(RuntimeError):
    pass


def login():
    names = ("HOPSWORKS_API_KEY", "HOPSWORKS_PROJECT")
    missing = [name for name in names if not os.environ.get(name)]
    if missing:
        joined = ", ".join(missing)
        raise HopsworksConfigurationError(
            f"Missing required environment variables: {joined}."
        )

    project = os.environ["HOPSWORKS_PROJECT"]
    api_key = os.environ["HOPSWORKS_API_KEY"]
    host = os.environ.get("HOPSWORKS_HOST")
    if host:
        return hopsworks.login(
            host=host,
            port=443,
            project=project,
            api_key_value=api_key,
        )

    return hopsworks.login(project=project, api_key_value=api_key)


def prepare_feature_group_rows(frame: pd.DataFrame) -> pd.DataFrame:
    if TIME_COLUMN not in frame.columns:
        raise ValueError(f"Input frame must contain {TIME_COLUMN!r}.")

    result = frame.copy(deep=True)
    timestamps = pd.to_datetime(result[TIME_COLUMN], utc=True, errors="coerce")
    if timestamps.isna().any():
        raise ValueError("Input frame contains invalid timestamps.")
    if timestamps.duplicated().any():
        raise ValueError("Input frame contains duplicate timestamps.")
    if not timestamps.eq(timestamps.dt.floor("h")).all():
        raise ValueError("Input timestamps must be aligned to UTC hours.")

    result[TIME_COLUMN] = timestamps
    result["city"] = CITY_NAME
    return result.sort_values(TIME_COLUMN).reset_index(drop=True)


def get_or_create_feature_groups(feature_store):
    observations = feature_store.get_or_create_feature_group(
        name=OBSERVATIONS_GROUP,
        version=1,
        description="Aligned and imputed hourly weather and air-quality observations.",
        primary_key=[TIME_COLUMN],
        event_time=TIME_COLUMN,
        time_travel_format="HUDI",
        online_enabled=False,
        stream=True,
    )
    features = feature_store.get_or_create_feature_group(
        name=FEATURES_GROUP,
        version=1,
        description="Hourly forecasting features and 24-hour targets.",
        primary_key=[TIME_COLUMN],
        event_time=TIME_COLUMN,
        time_travel_format="HUDI",
        online_enabled=False,
        stream=True,
    )
    return observations, features


def upsert_rows(feature_group, frame: pd.DataFrame) -> None:
    feature_group.insert(frame, operation="upsert", wait=True)
import contextlib
import io
import os
from pathlib import Path

import hopsworks
import pandas as pd
from dotenv import load_dotenv

from agentweather.config import CITY_NAME
from agentweather.sources._common import TIME_COLUMN


load_dotenv()

OBSERVATIONS_GROUP = "karachi_observations"
FEATURES_GROUP = "karachi_features"
# Version 1 is keyed on a timestamp column and cannot merge existing rows.
FEATURE_GROUP_VERSION = 2
EPOCH_COLUMN = "ts_epoch"
FEATURE_CACHE = Path(__file__).resolve().parents[2] / "data" / "processed" / "features.csv"

_INT_COLUMNS = ("hour", "day", "month", "day_of_week")
_BIGINT_COLUMNS = (EPOCH_COLUMN, "wind_dir")
_DTYPES = {
    "bigint": "Int64",
    "int": "Int32",
    "double": "float64",
    "boolean": "bool",
}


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
    host = os.environ.get("HOPSWORKS_HOST", "").strip()
    if not host:
        # An unset GitHub secret arrives as "", which the client would still read.
        os.environ.pop("HOPSWORKS_HOST", None)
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


def _default_type(column: str) -> str:
    """Offline type of a column in a feature group that has no schema yet."""
    if column == TIME_COLUMN:
        return "timestamp"
    if column == "city":
        return "string"
    if column in _BIGINT_COLUMNS:
        return "bigint"
    if column in _INT_COLUMNS:
        return "int"
    if column.endswith("_imputed") or column == "is_forecast_row":
        return "boolean"
    return "double"


def to_stored_schema(frame: pd.DataFrame, features=None) -> pd.DataFrame:
    """Derive ts_epoch and cast a frame to the feature group's stored schema.

    ``features`` is the group's ``features`` list; it is empty before the first
    insert, when the default types above define the schema.
    """
    result = frame.copy(deep=True)
    timestamps = pd.to_datetime(result[TIME_COLUMN], utc=True).astype(
        "datetime64[us, UTC]"
    )
    result[TIME_COLUMN] = timestamps
    epoch = pd.Timestamp("1970-01-01", tz="UTC")
    result[EPOCH_COLUMN] = (timestamps - epoch) // pd.Timedelta(seconds=1)

    stored = {feature.name: feature.type for feature in features or []}
    if stored:
        missing = sorted(set(stored) - set(result.columns))
        extra = sorted(set(result.columns) - set(stored))
        if missing or extra:
            raise ValueError(
                f"Frame does not match the stored schema; missing={missing}, "
                f"extra={extra}."
            )
        result = result.loc[:, list(stored)]

    for column in result.columns:
        offline_type = stored.get(column) or _default_type(column)
        if column == TIME_COLUMN or offline_type == "string":
            continue
        values = result[column]
        if offline_type in ("int", "bigint"):
            # Circular interpolation can leave fractional wind directions.
            values = pd.to_numeric(values).astype("float64").round()
            if column == "wind_dir":
                values = values % 360
        elif offline_type == "boolean" and values.isna().any():
            raise ValueError(f"Boolean column {column!r} has missing values.")
        result[column] = values.astype(_DTYPES[offline_type])
    return result


def get_or_create_feature_groups(feature_store):
    def get_or_create(name: str, description: str):
        return feature_store.get_or_create_feature_group(
            name=name,
            version=FEATURE_GROUP_VERSION,
            description=description,
            primary_key=[EPOCH_COLUMN],
            event_time=EPOCH_COLUMN,
            hudi_precombine_key=EPOCH_COLUMN,
            time_travel_format="HUDI",
            online_enabled=False,
            stream=True,
        )

    return (
        get_or_create(
            OBSERVATIONS_GROUP,
            "Aligned and imputed hourly weather and air-quality observations.",
        ),
        get_or_create(
            FEATURES_GROUP, "Hourly forecasting features and 24-hour targets."
        ),
    )


def upsert_rows(feature_group, frame: pd.DataFrame) -> None:
    feature_group.insert(
        to_stored_schema(frame, feature_group.features),
        operation="upsert",
        wait=True,
    )


def read_groups() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Read both current feature groups, sorted by time with UTC timestamps."""
    feature_store = login().get_feature_store()
    frames = []
    for name in (OBSERVATIONS_GROUP, FEATURES_GROUP):
        group = feature_store.get_feature_group(name, version=FEATURE_GROUP_VERSION)
        frame = group.read(dataframe_type="pandas")
        frame[TIME_COLUMN] = pd.to_datetime(frame[TIME_COLUMN], utc=True)
        frames.append(frame.sort_values(TIME_COLUMN).reset_index(drop=True))
    return frames[0], frames[1]


def load_features(*, refresh: bool = False, path: Path = FEATURE_CACHE) -> pd.DataFrame:
    """Read the feature group, using the local CSV copy unless refresh is set."""
    if refresh or not path.exists():
        quiet = io.StringIO()
        with contextlib.redirect_stdout(quiet), contextlib.redirect_stderr(quiet):
            group = login().get_feature_store().get_feature_group(
                FEATURES_GROUP, version=FEATURE_GROUP_VERSION
            )
            frame = group.read(dataframe_type="pandas")
        path.parent.mkdir(parents=True, exist_ok=True)
        # Write beside the cache first so an interrupted run leaves no half file.
        partial = path.with_suffix(".partial")
        frame.to_csv(partial, index=False)
        partial.replace(path)

    frame = pd.read_csv(path)
    frame[TIME_COLUMN] = pd.to_datetime(frame[TIME_COLUMN], utc=True)
    return frame.sort_values(TIME_COLUMN).reset_index(drop=True)

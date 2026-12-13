import logging
import time
from collections.abc import Callable
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from io import StringIO

import pandas as pd
import requests

from agentweather.alignment import align_hourly
from agentweather.config import TARGET_COLUMNS
from agentweather.features import build_features
from agentweather.imputation import impute_missing
from agentweather.sources import open_meteo
from agentweather.sources._common import SUPPORT_COLUMNS, TIME_COLUMN
from agentweather.store import (
    get_or_create_feature_groups,
    login,
    prepare_feature_group_rows,
    upsert_rows,
)


logger = logging.getLogger(__name__)
HISTORY_HOURS = 72
UPSERT_HOURS = 48
SOURCE_ATTEMPTS = 2


class IngestionError(RuntimeError):
    pass


def prepare_ingestion_batch(
    source_frame: pd.DataFrame,
    now: datetime | pd.Timestamp,
    history_hours: int = HISTORY_HOURS,
    upsert_hours: int = UPSERT_HOURS,
) -> tuple[pd.DataFrame, pd.DataFrame, int]:
    if source_frame.empty:
        raise IngestionError("Open-Meteo returned no hourly rows.")

    aligned = align_hourly(source_frame)
    current_hour = pd.Timestamp(now)
    if current_hour.tzinfo is None:
        current_hour = current_hour.tz_localize("UTC")
    else:
        current_hour = current_hour.tz_convert("UTC")
    current_hour = current_hour.floor("h")
    aligned = aligned.loc[aligned[TIME_COLUMN] <= current_hour]
    if len(aligned) < history_hours:
        raise IngestionError(
            f"Open-Meteo returned only {len(aligned)} past hours; "
            f"{history_hours} are required."
        )

    history = aligned.tail(history_hours).reset_index(drop=True)
    imputed = impute_missing(history)
    required_columns = (*TARGET_COLUMNS, *SUPPORT_COLUMNS)
    missing_columns = [
        column
        for column in required_columns
        if column not in imputed.columns or imputed[column].isna().any()
    ]
    if missing_columns:
        raise IngestionError(
            "Required observations remain missing after imputation: "
            + ", ".join(missing_columns)
        )

    feature_frame = build_features(imputed)
    recent_features = feature_frame.tail(upsert_hours).copy()
    derived_columns = [
        column
        for column in feature_frame.columns
        if "_diff_" in column
        or "_rolling_" in column
        or column.endswith("_lag_24h")
    ]
    if recent_features[derived_columns].isna().any().any():
        raise IngestionError(
            "Recent feature rows are incomplete after rolling and lag calculations."
        )

    recent_observations = imputed.tail(upsert_hours).copy()
    forecast_rows = recent_features["is_forecast_row"]
    target_columns = [f"target_{column}" for column in TARGET_COLUMNS]
    if recent_features.loc[forecast_rows, target_columns].notna().any().any():
        raise IngestionError("Forecast rows unexpectedly contain target values.")
    if recent_features.loc[~forecast_rows, target_columns].isna().any().any():
        raise IngestionError("Known target values are missing from recent rows.")

    imputed_count = int(
        recent_observations.loc[
            :,
            [column for column in recent_observations if column.endswith("_imputed")],
        ].sum().sum()
    )
    return (
        prepare_feature_group_rows(recent_observations),
        prepare_feature_group_rows(recent_features),
        imputed_count,
    )


def _fetch_batch(
    fetcher: Callable[[], pd.DataFrame],
    now: datetime | pd.Timestamp,
    sleep: Callable[[float], None],
    history_hours: int,
    upsert_hours: int,
) -> tuple[pd.DataFrame, pd.DataFrame, int]:
    last_error: IngestionError | None = None
    for attempt in range(1, SOURCE_ATTEMPTS + 1):
        try:
            return prepare_ingestion_batch(
                fetcher(), now, history_hours, upsert_hours
            )
        except (IngestionError, requests.RequestException) as error:
            last_error = (
                error
                if isinstance(error, IngestionError)
                else IngestionError(
                    f"Open-Meteo request failed ({type(error).__name__})."
                )
            )
            logger.warning(
                "Open-Meteo attempt %d/%d failed: %s",
                attempt,
                SOURCE_ATTEMPTS,
                type(error).__name__,
            )
            if attempt < SOURCE_ATTEMPTS:
                sleep(1)

    if last_error is None:
        raise IngestionError("Open-Meteo source failed without an error detail.")
    raise IngestionError(
        f"Open-Meteo source failed after {SOURCE_ATTEMPTS} attempts: {last_error}"
    )


def run_ingestion(
    *,
    fetcher: Callable[[], pd.DataFrame] | None = None,
    feature_groups: tuple[object, object] | None = None,
    now: datetime | pd.Timestamp | None = None,
    sleep: Callable[[float], None] = time.sleep,
    history_hours: int = HISTORY_HOURS,
    upsert_hours: int = UPSERT_HOURS,
) -> None:
    started = time.perf_counter()
    fetcher = fetcher or open_meteo.fetch_open_meteo_recent
    now = now or datetime.now(timezone.utc)
    try:
        observations, features, imputed_count = _fetch_batch(
            fetcher, now, sleep, history_hours, upsert_hours
        )
    except IngestionError:
        logger.error(
            "Ingestion failed before write: rows_per_group=0, imputed_values=0, "
            "duration_seconds=%.2f.",
            time.perf_counter() - started,
        )
        raise

    logger.info(
        "Prepared ingestion: rows_per_group=%d, imputed_values=%d.",
        len(observations),
        imputed_count,
    )
    try:
        if feature_groups is None:
            with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                feature_groups = get_or_create_feature_groups(
                    login().get_feature_store()
                )
        observation_group, feature_group = feature_groups
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            upsert_rows(observation_group, observations)
            upsert_rows(feature_group, features)
    except Exception as error:
        logger.error(
            "Ingestion write failed: rows_per_group=%d, imputed_values=%d, "
            "duration_seconds=%.2f.",
            len(observations),
            imputed_count,
            time.perf_counter() - started,
        )
        raise IngestionError(
            f"Hopsworks upsert failed ({type(error).__name__}); details redacted."
        ) from error

    logger.info(
        "Ingestion complete: rows_per_group=%d, imputed_values=%d, "
        "duration_seconds=%.2f.",
        len(observations),
        imputed_count,
        time.perf_counter() - started,
    )


def main(
    *,
    fetcher: Callable[[], pd.DataFrame] | None = None,
    feature_groups: tuple[object, object] | None = None,
    now: datetime | pd.Timestamp | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    try:
        run_ingestion(
            fetcher=fetcher,
            feature_groups=feature_groups,
            now=now,
            sleep=sleep,
        )
    except IngestionError as error:
        logger.error("%s", error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

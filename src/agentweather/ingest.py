import logging
import time
import warnings
from collections.abc import Callable
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from io import StringIO

import pandas as pd
import requests
from hopsworks.client.exceptions import JobExecutionException, RestAPIError

from agentweather.alignment import align_hourly
from agentweather.config import TARGET_COLUMNS
from agentweather.features import build_features
from agentweather.imputation import impute_missing
from agentweather.sources import open_meteo
from agentweather.sources._common import SUPPORT_COLUMNS, TIME_COLUMN
from agentweather.store import (
    FEATURES_GROUP,
    OBSERVATIONS_GROUP,
    get_or_create_feature_groups,
    login,
    prepare_feature_group_rows,
    upsert_rows,
)


logger = logging.getLogger(__name__)
HISTORY_HOURS = 72
UPSERT_HOURS = 48
SOURCE_ATTEMPTS = 2
UPSERT_ATTEMPTS = 3
UPSERT_RETRY_SECONDS = 120.0
# Server-side failures only. Authentication and permission errors are never retried.
RETRY_STATUS_CODES = frozenset({500, 502, 503, 504})
GUARD_TIMEOUT_SECONDS = 600.0
GUARD_POLL_SECONDS = 30.0
# hopsworks_common.job warns with this text, then returns without launching the job.
SKIPPED_WARNING = "Materialization job is already running, aborting new execution."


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


def _number(value: object) -> int | str:
    """Pass on integers only, so that no server text can reach the log."""
    return value if type(value) is int else "unknown"


def _error_codes(error: Exception) -> str:
    if not isinstance(error, RestAPIError):
        return ""
    status = _number(getattr(error.response, "status_code", None))
    code = _number(getattr(error, "error_code", None))
    return f" (HTTP status {status}, Hopsworks error code {code})"


def _is_retryable(error: Exception) -> bool:
    if isinstance(error, JobExecutionException):
        return True
    return (
        isinstance(error, RestAPIError)
        and getattr(error.response, "status_code", None) in RETRY_STATUS_CODES
    )


def _state_name(value: object) -> str:
    """Pass on state words only, so that no server text can reach the log."""
    if isinstance(value, str) and value.replace("_", "").isalpha() and value.isupper():
        return value
    return "unknown"


def _wait_for_materialization(
    name: str,
    feature_group: object,
    timeout_seconds: float,
    poll_seconds: float,
    sleep: Callable[[float], None],
) -> None:
    """Return once the group's last materialization execution is in a final state.

    A write made while one is unfinished is queued but not materialized, so this
    fails instead. The execution is never stopped here.
    """
    waited = 0.0
    logged = False
    while True:
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            # The client lists executions newest first.
            executions = feature_group.materialization_job.get_executions()
        if not executions:
            logger.info("Materialization of %s: no earlier execution.", name)
            return

        last = executions[0]
        execution_id = _number(last.id)
        state = _state_name(last.state)
        final_status = _state_name(last.final_status)
        if not logged:
            logger.info(
                "Materialization of %s: last execution %s, state %s, final status %s.",
                name,
                execution_id,
                state,
                final_status,
            )
            logged = True
        # The client uses the same test to decide whether to skip a launch.
        if last.final_status != "UNDEFINED":
            return
        if waited >= timeout_seconds:
            raise IngestionError(
                f"Materialization of {name} is still unfinished after "
                f"{waited:.0f} s: execution {execution_id}, state {state}. "
                f"Nothing was written to {name}."
            )
        sleep(poll_seconds)
        waited += poll_seconds


def _upsert_with_retry(
    name: str,
    feature_group: object,
    frame: pd.DataFrame,
    wait_seconds: float,
    sleep: Callable[[float], None],
    guard_timeout_seconds: float,
    guard_poll_seconds: float,
) -> None:
    """Upsert, retrying a failed Hopsworks job or a temporary server error."""
    guard_passed = False
    for attempt in range(1, UPSERT_ATTEMPTS + 1):
        started = time.perf_counter()
        try:
            if not guard_passed:
                _wait_for_materialization(
                    name,
                    feature_group,
                    guard_timeout_seconds,
                    guard_poll_seconds,
                    sleep,
                )
                guard_passed = True
            # Warnings are recorded here because stderr is discarded.
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                    upsert_rows(feature_group, frame)
        except Exception as error:
            # Only the class name and numeric codes are logged; messages can carry secrets.
            logger.warning(
                "Upsert of %s, attempt %d/%d failed: %s%s after %.1f s.",
                name,
                attempt,
                UPSERT_ATTEMPTS,
                type(error).__name__,
                _error_codes(error),
                time.perf_counter() - started,
            )
            if not _is_retryable(error) or attempt == UPSERT_ATTEMPTS:
                raise
            sleep(wait_seconds)
        else:
            if any(SKIPPED_WARNING in str(warning.message) for warning in caught):
                raise IngestionError(
                    f"The rows for {name} were not materialized: the client did not "
                    "launch the job because an execution was still running."
                )
            logger.info(
                "Upsert of %s, attempt %d/%d succeeded after %.1f s.",
                name,
                attempt,
                UPSERT_ATTEMPTS,
                time.perf_counter() - started,
            )
            return


def run_ingestion(
    *,
    fetcher: Callable[[], pd.DataFrame] | None = None,
    feature_groups: tuple[object, object] | None = None,
    now: datetime | pd.Timestamp | None = None,
    sleep: Callable[[float], None] = time.sleep,
    history_hours: int = HISTORY_HOURS,
    upsert_hours: int = UPSERT_HOURS,
    upsert_wait_seconds: float = UPSERT_RETRY_SECONDS,
    guard_timeout_seconds: float = GUARD_TIMEOUT_SECONDS,
    guard_poll_seconds: float = GUARD_POLL_SECONDS,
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
        for name, group, rows in (
            (OBSERVATIONS_GROUP, observation_group, observations),
            (FEATURES_GROUP, feature_group, features),
        ):
            _upsert_with_retry(
                name,
                group,
                rows,
                upsert_wait_seconds,
                sleep,
                guard_timeout_seconds,
                guard_poll_seconds,
            )
    except Exception as error:
        logger.error(
            "Ingestion write failed: rows_per_group=%d, imputed_values=%d, "
            "duration_seconds=%.2f.",
            len(observations),
            imputed_count,
            time.perf_counter() - started,
        )
        if isinstance(error, IngestionError):
            raise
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

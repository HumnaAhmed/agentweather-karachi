"""Train every candidate on the production split and score it on the latest days."""

import contextlib
import io
import json
import time
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from agentweather import model_config as config
from agentweather.config import TARGET_COLUMNS
from agentweather.hurdle import fit_hurdle
from agentweather.lstm import fit_lstm
from agentweather.metrics import score
from agentweather.models_ml import fit_model
from agentweather.predictors import (
    BaselinePredictor,
    LstmPredictor,
    RowPredictor,
    SarimaxPredictor,
    load_predictor,
    save_predictor,
)
from agentweather.report import beats
from agentweather.sarimax import at_origin_hours, fit_candidate
from agentweather.sources._common import TIME_COLUMN
from agentweather.splits import HORIZON, training_frame
from agentweather.store import FEATURE_GROUP_VERSION, FEATURES_GROUP, login


CANDIDATE_DIR = Path(__file__).resolve().parents[2] / "artifacts" / "candidates"


@dataclass
class Window:
    """The split one target is trained and scored on."""

    train: pd.DataFrame
    validation: pd.DataFrame
    # Positions in ``frame`` of the validation rows that are scored.
    scored: list[int]
    days: int
    wet_rows: int
    # False when a rain target cannot reach MIN_WET_ROWS in the longest window.
    enough_wet: bool


@dataclass
class TrainingRun:
    frame: pd.DataFrame
    windows: dict[str, Window]
    predictors: dict
    results: pd.DataFrame
    seconds: dict[str, float]


def read_features() -> pd.DataFrame:
    """karachi_features straight from the Feature Store, not the local CSV copy."""
    quiet = io.StringIO()
    with contextlib.redirect_stdout(quiet), contextlib.redirect_stderr(quiet):
        group = login().get_feature_store().get_feature_group(
            FEATURES_GROUP, version=FEATURE_GROUP_VERSION
        )
        frame = group.read(dataframe_type="pandas")
    frame[TIME_COLUMN] = pd.to_datetime(frame[TIME_COLUMN], utc=True)
    return ordered_hourly(frame)


def ordered_hourly(frame: pd.DataFrame) -> pd.DataFrame:
    """SARIMAX and the LSTM need one row for every hour."""
    result = frame.sort_values(TIME_COLUMN).reset_index(drop=True)
    steps = result[TIME_COLUMN].diff().iloc[1:]
    if not steps.eq(pd.Timedelta(hours=1)).all():
        raise ValueError(f"The feature table has {int((steps != pd.Timedelta(hours=1)).sum())} "
                         "gaps or repeated hours.")
    return result


def production_split(
    frame: pd.DataFrame, days: int = config.VALIDATION_DAYS
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Validation is the last ``days`` of rows with a target; train ends 24h before it."""
    rows = training_frame(frame)
    start = rows[TIME_COLUMN].iloc[-1] - pd.Timedelta(days=days)
    validation = rows.loc[rows[TIME_COLUMN] > start]
    train = rows.loc[rows[TIME_COLUMN] + HORIZON < validation[TIME_COLUMN].iloc[0]]
    if train.empty:
        raise ValueError("No training rows are left before the validation window.")
    return train, validation


def count_wet(validation: pd.DataFrame) -> int:
    return int((validation["target_precip_mm"] > 0).sum())


def validation_days(frame: pd.DataFrame, column: str) -> tuple[int, bool]:
    """Window length for one target, and whether it holds enough wet hours."""
    if column not in config.SPARSE_TARGETS:
        return config.VALIDATION_DAYS, True
    for days in range(config.VALIDATION_DAYS, config.MAX_VALIDATION_DAYS + 1):
        if count_wet(production_split(frame, days)[1]) >= config.MIN_WET_ROWS:
            return days, True
    return config.MAX_VALIDATION_DAYS, False


def make_window(frame: pd.DataFrame, column: str) -> Window:
    days, enough = validation_days(frame, column)
    train, validation = production_split(frame, days)
    scored = validation if config.SCORING_HOURS is None else at_origin_hours(
        validation, config.SCORING_HOURS
    )
    position = pd.Series(frame.index, index=frame[TIME_COLUMN])
    return Window(
        train, validation, position.loc[scored[TIME_COLUMN]].tolist(),
        days, count_wet(validation), enough,
    )


def choose_champion(metrics: dict[str, dict]) -> str:
    """The lowest RMSE among the families that beat the baseline, else the baseline."""
    baseline = metrics["baseline"]["rmse"]
    eligible = [
        family
        for family in config.FAMILIES
        if family != "baseline" and family in metrics and metrics[family]["rmse"] < baseline
    ]
    if not eligible:
        return "baseline"
    return min(eligible, key=lambda family: metrics[family]["rmse"])


def score_rows(predictor, frame: pd.DataFrame, positions: list[int]) -> dict[str, float]:
    actual = frame[f"target_{predictor.column}"].iloc[positions]
    return score(actual, predictor.predict(frame, positions), predictor.column)


def _fit(family: str, column: str, train: pd.DataFrame, validation: pd.DataFrame, shared: dict):
    if family == "baseline":
        return BaselinePredictor(column)
    if family in ("ridge", "random_forest"):
        setting = (
            {"alpha": config.RIDGE_ALPHA[column]}
            if family == "ridge"
            else config.RANDOM_FOREST[column]
        )
        # With one setting the validation rows are only scored, never used to choose.
        model = fit_model(
            train, validation, column, family, settings=[setting], n_estimators=config.N_TREES
        )
        return RowPredictor(column, family, model)
    if family == "sarimax":
        series = shared["frame"].set_index(TIME_COLUMN)[column]
        history = series.loc[: train[TIME_COLUMN].iloc[-1]]
        return SarimaxPredictor(column, fit_candidate(history, column, config.SARIMAX_SPEC[column]))
    if family == "lstm":
        if "lstm" not in shared:
            shared["lstm"] = fit_lstm(train, **config.LSTM)
        return LstmPredictor(column, shared["lstm"])
    model = fit_hurdle(
        train,
        settings=[config.HURDLE_SETTING],
        threshold=config.HURDLE_THRESHOLD,
        n_estimators=config.N_TREES,
    )
    return RowPredictor(column, family, model)


def _families_for(column: str, families) -> list[str]:
    return [name for name in families if name != "hurdle_rf" or column == "precip_mm"]


def train_candidates(frame: pd.DataFrame, families=config.FAMILIES) -> TrainingRun:
    frame = ordered_hourly(frame)
    windows = {column: make_window(frame, column) for column in TARGET_COLUMNS}

    # Targets with the same window length share one LSTM.
    shared = {window.days: {"frame": frame} for window in windows.values()}
    predictors, seconds, rows = {}, {}, []
    for family in families:
        started = time.perf_counter()
        for column in TARGET_COLUMNS:
            if family not in _families_for(column, families):
                continue
            window = windows[column]
            predictor = _fit(
                family, column, window.train, window.validation, shared[window.days]
            )
            predictors[column, family] = predictor
            rows.append(
                {"target": column, "family": family}
                | score_rows(predictor, frame, window.scored)
            )
        seconds[family] = time.perf_counter() - started

    results = pd.DataFrame(rows)
    results["beats_all"], results["eligible"], results["champion"] = False, False, False
    for column, part in results.groupby("target", sort=False):
        metrics = part.set_index("family").to_dict("index")
        winner = choose_champion(metrics)
        for index, row in part.iterrows():
            if row["family"] == "baseline":
                results.loc[index, "champion"] = winner == "baseline"
                continue
            results.loc[index, "beats_all"] = all(beats(row, metrics["baseline"]).values())
            results.loc[index, "eligible"] = row["rmse"] < metrics["baseline"]["rmse"]
            results.loc[index, "champion"] = row["family"] == winner
    order = {column: number for number, column in enumerate(TARGET_COLUMNS)}
    results = results.sort_values("target", key=lambda s: s.map(order), kind="stable")
    return TrainingRun(frame, windows, predictors, results.reset_index(drop=True), seconds)


def champion_families(results: pd.DataFrame) -> dict[str, str]:
    return dict(results.loc[results["champion"], ["target", "family"]].itertuples(index=False))


def save_candidates(run: TrainingRun, folder: Path = CANDIDATE_DIR) -> None:
    for (column, family), predictor in run.predictors.items():
        save_predictor(predictor, folder / column / family)
    (folder / "champions.json").write_text(
        json.dumps(champion_families(run.results), indent=2), encoding="utf-8"
    )


def load_local_champions(folder: Path = CANDIDATE_DIR) -> dict:
    chosen = json.loads((folder / "champions.json").read_text(encoding="utf-8"))
    return {column: load_predictor(folder / column / family) for column, family in chosen.items()}

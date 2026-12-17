"""Markdown tables shared by the model reports."""

import pandas as pd

from agentweather.config import TARGET_COLUMNS
from agentweather.metrics import score


CHECKS = ("RMSE", "MAE", "R2")


def beats(model: dict, baseline: dict) -> dict[str, bool]:
    return {
        "RMSE": model["rmse"] < baseline["rmse"],
        "MAE": model["mae"] < baseline["mae"],
        "R2": model["r2"] > baseline["r2"],
    }


def score_models(actual: pd.DataFrame, predictions: dict[str, pd.DataFrame]) -> dict:
    """Scores per (target, model label), over the rows of ``actual``.

    ``actual`` has target_<name> columns indexed by timestamp. Each prediction
    frame has one column per target it covers, with the same kind of index.
    """
    scores = {}
    for column in TARGET_COLUMNS:
        for label, frame in predictions.items():
            if column not in frame:
                continue
            predicted = frame[column].reindex(actual.index)
            if predicted.isna().any():
                raise ValueError(f"{label} has no prediction for some {column} rows.")
            scores[column, label] = score(actual[f"target_{column}"], predicted, column)
    return scores


def score_table(scores: dict, baseline: str = "Baseline") -> list[str]:
    lines = [
        "| Target | Model | RMSE | MAE | R2 | beats baseline on RMSE | on MAE | on R2 |",
        "|---|---|---:|---:|---:|---|---|---|",
    ]
    for (column, label), result in scores.items():
        if label == baseline:
            verdict = ["", "", ""]
        else:
            won = beats(result, scores[column, baseline])
            verdict = ["yes" if won[check] else "no" for check in CHECKS]
        lines.append(
            f"| `{column}` | {label} | {result['rmse']:.4f} | {result['mae']:.4f} | "
            f"{result['r2']:.4f} | {' | '.join(verdict)} |"
        )
    return lines


def failures(scores: dict, baseline: str = "Baseline") -> list[str]:
    lines = []
    for (column, label), result in scores.items():
        if label == baseline:
            continue
        won = beats(result, scores[column, baseline])
        lost = [check for check in CHECKS if not won[check]]
        if lost:
            lines.append(f"- `{column}`, {label}: does not beat the baseline on {', '.join(lost)}.")
    return lines or ["- None: every model beats the baseline on all three metrics."]

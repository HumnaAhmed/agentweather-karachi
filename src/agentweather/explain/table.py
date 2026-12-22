"""The explanations feature group, defined like the six log tables in logstore.

Every time column is a bigint of UTC epoch seconds, and so are the key and the
event time. Importing this module adds the table to logstore.TABLES, so
logstore.open_group, to_frame and write_rows work for it.
"""

from agentweather import logstore
from agentweather.config import TARGET_COLUMNS


NAME = "explanations"

TABLE = logstore.LogTable(
    "event_id",
    {
        "event_id": "bigint", "created_at": "bigint", "metric": "string",
        "model_name": "string", "model_version": "bigint", "method": "string",
        "scope": "string", "feature": "string", "importance": "double", "rank": "bigint",
        "origin_time": "bigint", "sample_size": "bigint", "fit_score": "double",
        "unit": "string",
    },
    "SHAP and LIME explanations of the champion models, computed offline.",
)
logstore.TABLES.setdefault(NAME, TABLE)

# The position of a method in an id. Never reorder: ids must stay the same.
METHODS = {
    "shap": 0, "shap_wet_probability": 1, "shap_wet_amount": 2, "lime": 3,
    "lime_wet_probability": 4, "lime_sin": 5, "lime_cos": 6, "permutation_importance": 7,
}
GLOBAL, LOCAL = "global", "local"
SCOPES = {
    "shap": GLOBAL, "shap_wet_probability": GLOBAL, "shap_wet_amount": GLOBAL,
    "permutation_importance": GLOBAL, "lime": LOCAL, "lime_wet_probability": LOCAL,
    "lime_sin": LOCAL, "lime_cos": LOCAL,
}
MAX_FEATURES = 1000


def event_id(origin_epoch: int, metric: str, method: str, feature_index: int) -> int:
    """origin seconds * 100000 + metric index * 10000 + method index * 1000 + feature index.

    The same origin, model output and feature always give the same id, so running
    the script twice upserts instead of adding rows. About 1.8e14, which is also
    exact as a float (below 2**53).
    """
    if not 0 <= feature_index < MAX_FEATURES:
        raise ValueError("A model with 1000 or more features does not fit the id.")
    return (origin_epoch * 100_000 + TARGET_COLUMNS.index(metric) * 10_000
            + METHODS[method] * 1_000 + feature_index)


def rows_for(*, created_at, origin_epoch, metric, model_name, model_version, method, unit,
             values: dict, feature_names: list[str], sample_size, fit_score=None,
             keep: int | None = None) -> list[dict]:
    """Rows for one method of one metric. ``values`` maps feature name to importance.

    Ranked by absolute importance; ``keep`` limits the rows to the top ones.
    """
    ranked = sorted(values.items(), key=lambda item: -abs(item[1]))[:keep]
    return [
        {
            "event_id": event_id(origin_epoch, metric, method, feature_names.index(name)),
            "created_at": created_at, "metric": metric, "model_name": model_name,
            "model_version": int(model_version), "method": method, "scope": SCOPES[method],
            "feature": name, "importance": float(value), "rank": rank,
            "origin_time": origin_epoch, "sample_size": int(sample_size),
            "fit_score": None if fit_score is None else float(fit_score), "unit": unit,
        }
        for rank, (name, value) in enumerate(ranked, start=1)
    ]

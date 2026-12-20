"""Fixed settings of the daily training run. No search happens there.

docs/model_config.md says where each value came from.
"""

# Order matters: an exact tie in RMSE goes to the earlier family.
FAMILIES = ("baseline", "ridge", "random_forest", "sarimax", "lstm", "hurdle_rf")

VALIDATION_DAYS = 30
# Hours of the day (UTC) whose validation rows are scored; None scores every row.
SCORING_HOURS = None
# A new champion needs an RMSE below the registered one by more than this share.
REPLACEMENT_MARGIN = 0.02

# Rain targets are zero most of the time, so their window is stretched back until
# it holds this many wet hours. Proposed value; see docs/model_registry.md.
SPARSE_TARGETS = ("precip_mm", "precip_prob")
MIN_WET_ROWS = 50
MAX_VALIDATION_DAYS = 180

RIDGE_ALPHA = {
    "aqi": 1780.0,
    "temperature_c": 10.0,
    "precip_mm": 10000.0,
    "precip_prob": 10000.0,
    "humidity_pct": 316.0,
    "uv_index": 0.01,
    "wind_speed": 0.01,
    "wind_dir": 1780.0,
}

N_TREES = 100
RANDOM_FOREST = {
    "aqi": {"max_depth": None, "min_samples_leaf": 40},
    "temperature_c": {"max_depth": None, "min_samples_leaf": 40},
    "precip_mm": {"max_depth": 10, "min_samples_leaf": 20},
    "precip_prob": {"max_depth": 6, "min_samples_leaf": 5},
    "humidity_pct": {"max_depth": 10, "min_samples_leaf": 20},
    "uv_index": {"max_depth": 10, "min_samples_leaf": 5},
    "wind_speed": {"max_depth": None, "min_samples_leaf": 20},
    "wind_dir": {"max_depth": 10, "min_samples_leaf": 40},
}

SARIMAX_SPEC = {column: {"order": (2, 1, 1), "trend": "n"} for column in RIDGE_ALPHA}
SARIMAX_SPEC["precip_prob"] = {"order": (3, 0, 2), "trend": "c"}

# A fixed number of epochs: early stopping would fit on the validation rows.
LSTM = {"lookback": 48, "units": 64, "batch_size": 64, "max_epochs": 5}

HURDLE_SETTING = {"max_depth": 6, "min_samples_leaf": 5}
HURDLE_THRESHOLD = 0.55

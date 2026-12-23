"""Drift settings in one place. Edit this file to change thresholds or turn training on.

Thresholds: chosen by Humna on 23 December 2026 from
docs/drift_thresholds_agent_windows.md (the agent's own windows: the last 168 hours
against the 168 hours before, evaluated every 3 hours). Each value says which table
and which column of that file it comes from. Humna's written justification is kept
separately. Keys are the column names of karachi_features.
"""

# Turn on to let drift start a training run. While False, drift is still
# computed and logged, but train_needed is never set.
DRIFT_TRAIN_ENABLED = False

# Window lengths of docs/drift_thresholds.md (one week against the week before);
# the model check uses the last week of ledger rows with actuals.
RECENT_HOURS = 168
REFERENCE_HOURS = 168
# Fewest distinct target hours with an actual value needed to judge one target.
# Provisional: one day.
MIN_MODEL_HOURS = 24
# No new drift-triggered training within this many hours of the last one.
COOLDOWN_HOURS = 24
# The action written to drift_log when a run asks for training.
TRAIN_ACTION = "train_requested"

# Targets whose error ratio is logged, and marked triggered when it is over its
# limit, but never sets train_needed (chosen by Humna: too unstable, most hours are dry).
ERROR_RATIO_LOG_ONLY = ("precip_mm", "precip_prob")

# Data drift, PSI: set C, each variable's own p99. Chosen by Humna.
PSI_LIMITS = {
    "aqi": 9.022,  # PSI table of drift_thresholds_agent_windows.md, column p99
    "temperature_c": 2.583,  # PSI table of drift_thresholds_agent_windows.md, column p99
    "precip_mm": 1.468,  # PSI table of drift_thresholds_agent_windows.md, column p99
    "precip_prob": 3.385,  # PSI table of drift_thresholds_agent_windows.md, column p99
    "humidity_pct": 3.853,  # PSI table of drift_thresholds_agent_windows.md, column p99
    "uv_index": 0.299,  # PSI table of drift_thresholds_agent_windows.md, column p99
    "wind_speed": 3.300,  # PSI table of drift_thresholds_agent_windows.md, column p99
    "wind_dir_sin": 4.170,  # PSI table of drift_thresholds_agent_windows.md, column p99
    "wind_dir_cos": 3.085,  # PSI table of drift_thresholds_agent_windows.md, column p99
    "pm2_5_ug_m3": 4.665,  # PSI table of drift_thresholds_agent_windows.md, column p99
    "pm10_ug_m3": 5.696,  # PSI table of drift_thresholds_agent_windows.md, column p99
}

# Data drift, KS statistic: set C, each variable's own p99. Chosen by Humna.
KS_LIMITS = {
    "aqi": 0.923,  # KS statistic table of drift_thresholds_agent_windows.md, column p99
    "temperature_c": 0.429,  # KS statistic table of drift_thresholds_agent_windows.md, column p99
    "precip_mm": 0.357,  # KS statistic table of drift_thresholds_agent_windows.md, column p99
    "precip_prob": 0.633,  # KS statistic table of drift_thresholds_agent_windows.md, column p99
    "humidity_pct": 0.675,  # KS statistic table of drift_thresholds_agent_windows.md, column p99
    "uv_index": 0.143,  # KS statistic table of drift_thresholds_agent_windows.md, column p99
    "wind_speed": 0.619,  # KS statistic table of drift_thresholds_agent_windows.md, column p99
    "wind_dir_sin": 0.690,  # KS statistic table of drift_thresholds_agent_windows.md, column p99
    "wind_dir_cos": 0.571,  # KS statistic table of drift_thresholds_agent_windows.md, column p99
    "pm2_5_ug_m3": 0.734,  # KS statistic table of drift_thresholds_agent_windows.md, column p99
    "pm10_ug_m3": 0.788,  # KS statistic table of drift_thresholds_agent_windows.md, column p99
}

# Model drift, error ratio: set B, each target's own p95. Chosen by Humna. The ratio
# in that file is a naive-forecast stand-in, not the champions' own error.
ERROR_RATIO_LIMITS = {
    "aqi": 1.959,  # Error ratio table of drift_thresholds_agent_windows.md, column p95
    "temperature_c": 1.950,  # Error ratio table of drift_thresholds_agent_windows.md, column p95
    "precip_mm": 17.427,  # Error ratio table of drift_thresholds_agent_windows.md, column p95
    "precip_prob": 4.813,  # Error ratio table of drift_thresholds_agent_windows.md, column p95
    "humidity_pct": 2.034,  # Error ratio table of drift_thresholds_agent_windows.md, column p95
    "uv_index": 2.295,  # Error ratio table of drift_thresholds_agent_windows.md, column p95
    "wind_speed": 1.526,  # Error ratio table of drift_thresholds_agent_windows.md, column p95
    "wind_dir": 1.957,  # Error ratio table of drift_thresholds_agent_windows.md, column p95
}

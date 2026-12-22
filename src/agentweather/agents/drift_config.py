"""Drift settings in one place. Edit this file to change thresholds or turn training on.

Every threshold below is provisional, to be chosen and justified by Humna. The
values are set B of docs/drift_thresholds.md: each variable's own 95th percentile
of week-to-week history (the error ratios are from the naive forecast, not from
the champions). Keys are the column names of karachi_features.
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

# Provisional, to be chosen and justified by Humna.
PSI_LIMITS = {
    "aqi": 7.108, "temperature_c": 1.641, "precip_mm": 0.619, "precip_prob": 1.547,
    "humidity_pct": 2.437, "uv_index": 0.154, "wind_speed": 2.322,
    "wind_dir_sin": 2.394, "wind_dir_cos": 1.744, "pm2_5_ug_m3": 3.448, "pm10_ug_m3": 4.490,
}
# Provisional, to be chosen and justified by Humna.
KS_LIMITS = {
    "aqi": 0.883, "temperature_c": 0.367, "precip_mm": 0.285, "precip_prob": 0.438,
    "humidity_pct": 0.511, "uv_index": 0.118, "wind_speed": 0.517,
    "wind_dir_sin": 0.579, "wind_dir_cos": 0.398, "pm2_5_ug_m3": 0.664, "pm10_ug_m3": 0.729,
}
# Provisional, to be chosen and justified by Humna.
ERROR_RATIO_LIMITS = {
    "aqi": 1.813, "temperature_c": 2.036, "precip_mm": 10.876, "precip_prob": 4.554,
    "humidity_pct": 1.958, "uv_index": 2.079, "wind_speed": 1.444, "wind_dir": 1.901,
}

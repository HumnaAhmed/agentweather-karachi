"""Small analysis functions for the exploratory report in docs/eda_findings.md."""

import numpy as np
import pandas as pd
from statsmodels.tsa.stattools import adfuller

from agentweather.baseline import circular_difference
from agentweather.config import TIMEZONE
from agentweather.imputation import night_hours
from agentweather.sources._common import TIME_COLUMN


# Upper bound of each category, applied after rounding to a whole number.
# AQI: https://www.airnow.gov/aqi/aqi-basics/
AQI_CATEGORIES = (
    (50, "Good"),
    (100, "Moderate"),
    (150, "Unhealthy for Sensitive Groups"),
    (200, "Unhealthy"),
    (300, "Very Unhealthy"),
    (np.inf, "Hazardous"),
)
# UV: https://www.canada.ca/en/environment-climate-change/services/weather-health/uv-index-sun-safety.html
UV_CATEGORIES = (
    (2, "Low"),
    (5, "Moderate"),
    (7, "High"),
    (10, "Very High"),
    (np.inf, "Extreme"),
)
LAGS = (1, 24, 168)


def summary_stats(values: pd.Series) -> dict[str, float]:
    data = values.dropna().astype(float)
    return {
        "count": int(data.size),
        "mean": data.mean(),
        "std": data.std(),
        "min": data.min(),
        "p25": data.quantile(0.25),
        "median": data.median(),
        "p75": data.quantile(0.75),
        "p95": data.quantile(0.95),
        "max": data.max(),
        "skew": data.skew(),
    }


def missing_and_imputed(frame: pd.DataFrame, column: str) -> dict[str, float]:
    flag = f"{column}_imputed"
    return {
        "missing_share": float(frame[column].isna().mean()),
        "imputed_share": float(frame[flag].astype(bool).mean()) if flag in frame else 0.0,
    }


def iqr_outliers(values: pd.Series) -> dict[str, float]:
    data = values.dropna().astype(float)
    q1, q3 = data.quantile([0.25, 0.75])
    low, high = q1 - 1.5 * (q3 - q1), q3 + 1.5 * (q3 - q1)
    outside = (data < low) | (data > high)
    return {
        "lower_fence": low,
        "upper_fence": high,
        "count": int(outside.sum()),
        "share": float(outside.mean()),
    }


def local_times(frame: pd.DataFrame) -> pd.Series:
    return pd.to_datetime(frame[TIME_COLUMN], utc=True).dt.tz_convert(TIMEZONE)


def circular_mean(degrees: pd.Series) -> tuple[float, float]:
    """Return the mean direction and the resultant length (1 means no spread)."""
    radians = np.deg2rad(degrees.dropna().to_numpy(dtype=float))
    sine, cosine = np.sin(radians).mean(), np.cos(radians).mean()
    return float(np.rad2deg(np.arctan2(sine, cosine)) % 360), float(np.hypot(sine, cosine))


def daily_values(frame: pd.DataFrame, column: str, circular: bool = False) -> pd.Series:
    """Daily means over local days that have all 24 hours."""
    days = local_times(frame).dt.date
    groups = frame[column].astype(float).groupby(days.to_numpy())
    if circular:
        daily = groups.apply(lambda values: circular_mean(values)[0])
    else:
        daily = groups.mean()
    daily = daily[groups.count() == 24]
    daily.index = pd.to_datetime(daily.index)
    return daily


def profile(frame: pd.DataFrame, column: str, by: str, circular: bool = False) -> pd.Series:
    """Average by local hour of day (by="hour") or calendar month (by="month")."""
    key = getattr(local_times(frame).dt, by).to_numpy()
    groups = frame[column].astype(float).groupby(key)
    if circular:
        return groups.apply(lambda values: circular_mean(values)[0])
    return groups.mean()


def autocorrelations(values: pd.Series, lags: tuple[int, ...] = LAGS) -> dict[str, float]:
    """Autocorrelation of a contiguous hourly series."""
    data = values.astype(float).reset_index(drop=True)
    return {f"lag_{lag}h": float(data.autocorr(lag)) for lag in lags}


def adf_test(values: pd.Series, max_lag: int = 48) -> dict[str, float]:
    """Augmented Dickey-Fuller test; a small p-value rejects a unit root."""
    result = adfuller(values.dropna().to_numpy(dtype=float), maxlag=max_lag, autolag="AIC", result_object=False)
    return {
        "statistic": float(result[0]),
        "p_value": float(result[1]),
        "used_lag": int(result[2]),
        "critical_5pct": float(result[4]["5%"]),
    }


def category_shares(values: pd.Series, categories) -> dict[str, float]:
    data = values.dropna().astype(float).round()
    labels = [label for _, label in categories]
    edges = [-np.inf, *(upper for upper, _ in categories)]
    counts = pd.cut(data, edges, labels=labels).value_counts(normalize=True)
    return {label: float(counts[label]) for label in labels}


def share_above(values: pd.Series, threshold: float) -> float:
    return float((values.dropna() > threshold).mean())


def wet_shares(frame: pd.DataFrame) -> dict[str, float]:
    """A wet hour has precip_mm above zero; a wet local day has any wet hour."""
    wet = frame["precip_mm"] > 0
    days = wet.groupby(local_times(frame).dt.date.to_numpy())
    complete = days.size() == 24
    wet_days = days.max()[complete]
    return {
        "wet_hour_share": float(wet.mean()),
        "wet_hours": int(wet.sum()),
        "wet_day_share": float(wet_days.mean()),
        "wet_days": int(wet_days.sum()),
        "days": int(complete.sum()),
    }


def auc(scores: pd.Series, positive: pd.Series) -> float:
    """Chance that a random positive hour scores above a random negative one."""
    positive = positive.astype(bool)
    positives, negatives = int(positive.sum()), int((~positive).sum())
    if not positives or not negatives:
        return float("nan")
    ranks = scores.rank()
    return float(
        (ranks[positive].sum() - positives * (positives + 1) / 2) / (positives * negatives)
    )


def uv_night_and_day(frame: pd.DataFrame) -> dict[str, object]:
    night = night_hours(frame)
    uv = frame["uv_index"].astype(float)
    return {
        "night_hour_share": float(night.mean()),
        "night_zero_share": float((uv[night] == 0).mean()),
        "day_zero_share": float((uv[~night] == 0).mean()),
        "daytime_categories": category_shares(uv[~night], UV_CATEGORIES),
    }


def day_to_day_change(daily: pd.Series, circular: bool = False) -> float:
    """Mean absolute change between consecutive calendar days."""
    values = daily.asfreq("D")
    current, previous = values.iloc[1:].to_numpy(), values.iloc[:-1].to_numpy()
    change = circular_difference(current, previous) if circular else current - previous
    return float(np.nanmean(np.abs(change)))

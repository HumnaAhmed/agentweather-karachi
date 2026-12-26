"""Write the EDA figures and docs/eda/results.json from the version 2 feature groups."""

import argparse
import contextlib
import io
import json
import logging
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap

from agentweather import eda
from agentweather.baseline import naive_prediction, regression_metrics
from agentweather.config import TARGET_COLUMNS
from agentweather.sources._common import TIME_COLUMN
from agentweather.store import read_groups


ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "docs" / "eda"
# First row of the baseline comparison and the last hour it uses as an actual.
BASELINE_FIRST_ROW = 14035
BASELINE_END = pd.Timestamp("2026-12-10T23:00:00Z")

BLUE, ORANGE = "#257de0", "#f47230"
BLUES = ["#b7d3f6", "#6da7ec", "#257de0", "#104281"]
DIVERGING = LinearSegmentedColormap.from_list("blue_red", ["#257de0", "#f0efec", "#ec4647"])
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
UNITS = {
    "aqi": "US AQI",
    "temperature_c": "deg C",
    "precip_mm": "mm per hour",
    "precip_prob": "%",
    "humidity_pct": "%",
    "uv_index": "UV index",
    "wind_speed": "m/s",
    "wind_dir": "degrees",
}

plt.rcParams.update(
    {
        "figure.dpi": 100,
        "savefig.dpi": 100,
        "font.size": 9,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "axes.axisbelow": True,
        "grid.color": "#e6e6e6",
    }
)


def save(figure, name: str) -> None:
    figure.tight_layout()
    figure.savefig(OUT_DIR / f"{name}.png")
    plt.close(figure)


def bars(axis, labels, values, ylabel, color=BLUE, rotation=0) -> None:
    axis.bar(range(len(labels)), values, color=color, width=0.75)
    axis.set_xticks(range(len(labels)), labels, rotation=rotation)
    axis.set_ylabel(ylabel)
    axis.grid(axis="x", visible=False)


def metric_figures(frame: pd.DataFrame, column: str) -> dict[str, object]:
    circular = column == "wind_dir"
    unit = UNITS[column]
    values = frame[column].astype(float)

    figure, axis = plt.subplots(figsize=(7, 3))
    axis.hist(values.dropna(), bins=36 if circular else 50, color=BLUE, edgecolor="white", linewidth=0.5)
    if column in ("precip_mm", "precip_prob", "uv_index"):
        axis.set_yscale("log")
    axis.set(title=f"{column}: hourly distribution", xlabel=unit, ylabel="hours")
    save(figure, f"{column}_distribution")

    daily = eda.daily_values(frame, column, circular)
    figure, axis = plt.subplots(figsize=(9, 3))
    if circular:
        axis.scatter(daily.index, daily.to_numpy(), s=6, color=BLUE)
    else:
        axis.plot(daily.asfreq("D"), color=BLUE, linewidth=1)
    title = "daily circular mean" if circular else "daily mean"
    axis.set(title=f"{column}: {title} (Karachi days)", ylabel=unit)
    save(figure, f"{column}_daily")

    hourly = eda.profile(frame, column, "hour", circular)
    monthly = eda.profile(frame, column, "month", circular)
    figure, (left, right) = plt.subplots(1, 2, figsize=(9, 3), sharey=True)
    # A line would jump across the plot when a direction passes north.
    line = "none" if circular else "-"
    left.plot(hourly.index, hourly.to_numpy(), color=BLUE, linestyle=line, linewidth=2, marker="o", markersize=3)
    left.set(title=f"{column}: by local hour", xlabel="hour", ylabel=unit, xticks=range(0, 24, 3))
    right.plot(monthly.index, monthly.to_numpy(), color=BLUE, linestyle=line, linewidth=2, marker="o", markersize=4)
    if circular:
        left.set(ylim=(0, 360), yticks=range(0, 361, 90))
    right.set(title=f"{column}: by month")
    right.set_xticks(range(1, 13), MONTHS, rotation=45)
    save(figure, f"{column}_cycles")

    result = {
        "unit": unit,
        "summary": eda.summary_stats(values),
        **eda.missing_and_imputed(frame, column),
        "iqr_outliers": eda.iqr_outliers(values),
        "by_local_hour": hourly.to_dict(),
        "by_month": monthly.to_dict(),
        "daily_mean_std": daily.std(),
        "day_to_day_change": eda.day_to_day_change(daily, circular),
        "autocorrelation": eda.autocorrelations(values),
        "adf": eda.adf_test(values),
    }
    if circular:
        direction, length = eda.circular_mean(values)
        result["circular_mean"] = direction
        result["resultant_length"] = length
    return result


def aqi_analysis(frame: pd.DataFrame) -> dict[str, object]:
    aqi = frame["aqi"].astype(float)
    shares = eda.category_shares(aqi, eda.AQI_CATEGORIES)
    figure, axis = plt.subplots(figsize=(8, 3))
    labels = [label.replace(" for Sensitive Groups", "\nfor Sensitive Groups") for label in shares]
    bars(axis, labels, [100 * value for value in shares.values()], "% of hours")
    axis.bar_label(axis.containers[0], fmt="%.1f")
    axis.set_title("aqi: US EPA categories")
    save(figure, "aqi_categories")

    result = {
        "category_shares": shares,
        "share_above_100": eda.share_above(aqi, 100),
        "share_above_150": eda.share_above(aqi, 150),
        "particles": {},
    }
    figure, axes = plt.subplots(1, 2, figsize=(9, 3.2), sharey=True)
    for axis, column, label in zip(axes, ("pm2_5_ug_m3", "pm10_ug_m3"), ("PM2.5", "PM10")):
        particles = frame[column].astype(float)
        axis.scatter(particles, aqi, s=2, alpha=0.15, color=BLUE)
        axis.set(title=f"aqi against {label}", xlabel=f"{label} (ug/m3)", ylabel="US AQI")
        result["particles"][column] = {
            "pearson": aqi.corr(particles),
            "spearman": aqi.rank().corr(particles.rank()),
            "pearson_with_24h_mean": aqi.corr(particles.rolling(24).mean()),
        }
    save(figure, "aqi_particles")
    return result


def precipitation_analysis(frame: pd.DataFrame) -> dict[str, object]:
    amount = frame["precip_mm"].astype(float)
    probability = frame["precip_prob"].astype(float)
    wet = amount > 0
    wet_amounts = amount[wet]

    figure, axis = plt.subplots(figsize=(7, 3))
    intensity = pd.cut(
        wet_amounts.round(1),
        [0, 0.1, 0.2, 0.5, 1, 2.5, 7.5, np.inf],
        labels=["0.1", "0.2", "0.3-0.5", "0.6-1", "1.1-2.5", "2.6-7.5", ">7.5"],
    ).value_counts(sort=False)
    bars(axis, list(intensity.index), intensity.to_numpy(), "wet hours")
    axis.bar_label(axis.containers[0])
    axis.set(title="precip_mm: intensity of wet hours", xlabel="mm per hour")
    save(figure, "precip_mm_wet_intensity")

    bins = pd.cut(probability, [-1, 0, 10, 25, 50, 75, 100], labels=["0", "1-10", "11-25", "26-50", "51-75", "76-100"])
    by_bin = wet.groupby(bins, observed=False).agg(["mean", "size"])
    figure, axis = plt.subplots(figsize=(7, 3))
    bars(axis, list(by_bin.index), 100 * by_bin["mean"], "% of hours that were wet")
    axis.bar_label(axis.containers[0], fmt="%.1f")
    axis.set(title="Wet hours by precip_prob band", xlabel="precip_prob (%)")
    save(figure, "precip_prob_separation")

    thresholds = {}
    for threshold in (10, 25, 50):
        flagged = probability >= threshold
        thresholds[threshold] = {
            "wet_share_when_flagged": float(wet[flagged].mean()),
            "share_of_wet_hours_caught": float(flagged[wet].mean()),
        }
    return {
        **eda.wet_shares(frame),
        "wet_hour_intensity": eda.summary_stats(wet_amounts),
        "wet_hours_by_intensity": {label: int(count) for label, count in intensity.items()},
        "auc_precip_prob": eda.auc(probability, wet),
        "mean_prob_wet_hours": float(probability[wet].mean()),
        "mean_prob_dry_hours": float(probability[~wet].mean()),
        "wet_share_by_prob_band": {
            label: {"hours": int(row["size"]), "wet_share": row["mean"]}
            for label, row in by_bin.iterrows()
        },
        "thresholds": thresholds,
    }


def uv_analysis(frame: pd.DataFrame) -> dict[str, object]:
    uv = frame["uv_index"].astype(float)
    result = eda.uv_night_and_day(frame)
    result["all_hour_categories"] = eda.category_shares(uv, eda.UV_CATEGORIES)
    result["all_hour_zero_share"] = float((uv == 0).mean())

    labels = list(result["all_hour_categories"])
    figure, (left, right) = plt.subplots(1, 2, figsize=(9, 3), sharey=True)
    for axis, key, title in (
        (left, "all_hour_categories", "all hours"),
        (right, "daytime_categories", "daytime hours"),
    ):
        bars(axis, labels, [100 * result[key][label] for label in labels], "% of hours", rotation=30)
        axis.bar_label(axis.containers[0], fmt="%.1f")
        axis.set_title(f"uv_index categories, {title}")
    save(figure, "uv_index_categories")
    return result


def wind_analysis(frame: pd.DataFrame) -> dict[str, object]:
    direction = frame["wind_dir"].astype(float)
    speed = frame["wind_speed"].astype(float)
    sector = (((direction + 11.25) % 360) // 22.5).astype(int)
    speed_bins = pd.cut(speed, [-np.inf, 2, 4, 6, np.inf], labels=["<=2", "2-4", "4-6", ">6"])
    table = (
        pd.crosstab(sector, speed_bins, dropna=False).reindex(range(16), fill_value=0) / len(frame)
    )

    figure = plt.figure(figsize=(6, 5))
    axis = figure.add_subplot(projection="polar")
    axis.set_theta_zero_location("N")
    axis.set_theta_direction(-1)
    angles, bottom = np.deg2rad(np.arange(16) * 22.5), np.zeros(16)
    for label, color in zip(table.columns, BLUES):
        heights = 100 * table[label].to_numpy()
        axis.bar(angles, heights, width=np.deg2rad(20), bottom=bottom, color=color, label=f"{label} m/s")
        bottom += heights
    axis.set_title("Wind rose: % of hours by direction the wind comes from")
    axis.legend(loc="lower left", bbox_to_anchor=(1.0, 0.0))
    save(figure, "wind_dir_rose")

    result = {}
    figure, axes = plt.subplots(1, 2, figsize=(9, 3), sharey=True)
    for axis, column in zip(axes, ("wind_dir_sin", "wind_dir_cos")):
        component = frame[column].astype(float)
        axis.hist(component, bins=40, color=BLUE, edgecolor="white", linewidth=0.5)
        axis.set(title=column, xlabel="value", ylabel="hours")
        result[column] = {
            "summary": eda.summary_stats(component),
            "autocorrelation": eda.autocorrelations(component),
            "adf": eda.adf_test(component),
        }
    save(figure, "wind_dir_components")

    sectors = table.sum(axis=1)
    names = "N NNE NE ENE E ESE SE SSE S SSW SW WSW W WNW NW NNW".split()
    result["sector_shares"] = {names[index]: share for index, share in sectors.items()}
    return result


def correlation_analysis(frame: pd.DataFrame) -> dict[str, object]:
    columns = [column for column in TARGET_COLUMNS if column != "wind_dir"]
    columns += ["wind_dir_sin", "wind_dir_cos", "pm2_5_ug_m3", "pm10_ug_m3"]
    matrix = frame[columns].astype(float).corr()

    figure, axis = plt.subplots(figsize=(8, 7))
    image = axis.imshow(matrix, cmap=DIVERGING, vmin=-1, vmax=1)
    axis.set_xticks(range(len(columns)), columns, rotation=45, ha="right")
    axis.set_yticks(range(len(columns)), columns)
    axis.grid(False)
    for row in range(len(columns)):
        for column in range(len(columns)):
            axis.text(column, row, f"{matrix.iat[row, column]:.2f}", ha="center", va="center", fontsize=7)
    figure.colorbar(image, ax=axis, shrink=0.8)
    axis.set_title("Hourly Pearson correlation")
    save(figure, "correlation_heatmap")
    return matrix.to_dict()


def naive_scores(frame: pd.DataFrame, column: str, start: pd.Timestamp) -> dict[str, float]:
    """Score the value at t as the forecast for t + 24h, up to BASELINE_END."""
    horizon = pd.Timedelta(hours=24)
    times = frame[TIME_COLUMN]
    origins = frame.loc[(times >= start) & (times <= BASELINE_END - horizon)]
    actual = frame.set_index(TIME_COLUMN)[column].astype(float).reindex(origins[TIME_COLUMN] + horizon)
    predicted = naive_prediction(origins, column).astype(float)
    return regression_metrics(actual.to_numpy(), predicted.to_numpy(), circular=column == "wind_dir")


def baseline_comparison(frame: pd.DataFrame) -> dict[str, object]:
    times = frame[TIME_COLUMN]
    start = times.min() + pd.Timedelta(hours=BASELINE_FIRST_ROW)
    window = frame.loc[(times >= start) & (times <= BASELINE_END)]

    result = {}
    for column in TARGET_COLUMNS:
        circular = column == "wind_dir"
        change = eda.day_to_day_change(eda.daily_values(window, column, circular), circular)
        scores = naive_scores(frame, column, start)
        result[column] = {
            "naive_mae": scores["mae"],
            "naive_r2": scores["r2"],
            "day_to_day_change": change,
            "mae_over_day_to_day_change": scores["mae"] / change,
        }
        if not circular:
            spread = float(window[column].astype(float).std())
            result[column]["hourly_std"] = spread
            result[column]["mae_over_hourly_std"] = scores["mae"] / spread

    figure, (left, right) = plt.subplots(1, 2, figsize=(10, 3.2))
    for axis, key, title in (
        (left, "mae_over_hourly_std", "naive MAE / hourly std"),
        (right, "mae_over_day_to_day_change", "naive MAE / change in daily mean"),
    ):
        labels = [column for column in result if key in result[column]]
        bars(axis, labels, [result[column][key] for column in labels], "ratio", rotation=45)
        axis.bar_label(axis.containers[0], fmt="%.2f")
        axis.set_title(title)
    save(figure, "baseline_vs_variability")
    return result


def run(frame: pd.DataFrame) -> dict[str, object]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    results = {
        "data": {
            "rows": len(frame),
            "first_utc": str(frame[TIME_COLUMN].min()),
            "last_utc": str(frame[TIME_COLUMN].max()),
        },
        "metrics": {column: metric_figures(frame, column) for column in TARGET_COLUMNS},
        "aqi": aqi_analysis(frame),
        "precipitation": precipitation_analysis(frame),
        "uv": uv_analysis(frame),
        "wind": wind_analysis(frame),
        "correlation": correlation_analysis(frame),
        "baseline": baseline_comparison(frame),
    }
    text = json.dumps(_rounded(results), indent=1) + "\n"
    (OUT_DIR / "results.json").write_text(text, encoding="utf-8", newline="\n")
    return results


def _rounded(value):
    if isinstance(value, dict):
        return {str(key): _rounded(item) for key, item in value.items()}
    if isinstance(value, (float, np.floating)):
        return float(f"{value:.4g}")
    if isinstance(value, np.integer):
        return int(value)
    return value


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, help="pickle to reuse instead of reading again")
    cache = parser.parse_args().cache
    logging.disable(logging.CRITICAL)

    if cache and cache.exists():
        frame = pd.read_pickle(cache)
    else:
        quiet = io.StringIO()
        with contextlib.redirect_stdout(quiet), contextlib.redirect_stderr(quiet):
            frame, _ = read_groups()
        if cache:
            cache.parent.mkdir(parents=True, exist_ok=True)
            frame.to_pickle(cache)

    results = run(frame)
    print(json.dumps(_rounded(results["data"])))
    print(f"figures written: {len(list(OUT_DIR.glob('*.png')))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

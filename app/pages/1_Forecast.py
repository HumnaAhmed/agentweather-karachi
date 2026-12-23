"""The next 24 hours of all eight metrics."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

import common
from agentweather import dashboard_data as data


AQI_COLOURS = ("#00e400", "#ffff00", "#ff7e00", "#ff0000", "#8f3f97", "#7e0023")
UV_COLOURS = ("#289500", "#f7e400", "#f85900", "#d8001d", "#6b49c8")
UV_SOURCE = (
    "UV category names and limits: [Environment and Climate Change Canada]"
    "(https://www.canada.ca/en/environment-climate-change/services/weather-health/"
    "uv-index-sun-safety.html). The World Health Organization's question page groups the "
    "index only as 0-2, 3-7 and 8 and above."
)
HOVER = "%{x|%a %H:%M} Karachi<br>%{customdata} UTC<br>%{y:.2f}<extra>%{fullData.name}</extra>"


def times(rows: pd.DataFrame) -> dict:
    """Karachi time on the axis (without a zone, so Plotly keeps it) and UTC for the tooltip."""
    return {
        "x": data.to_local(rows["target_time_utc"]).dt.tz_localize(None),
        "customdata": rows["target_time_utc"].dt.strftime("%d %b %H:%M"),
    }


def line(rows: pd.DataFrame, metric: str, **options) -> go.Scatter:
    return go.Scatter(
        y=rows["value"], name=common.LABELS[metric], mode="lines+markers",
        hovertemplate=HOVER, **times(rows), **options,
    )


def show(figure: go.Figure, title: str) -> None:
    figure.update_layout(
        title=title, height=320, margin={"l": 10, "r": 10, "t": 50, "b": 10},
        xaxis_title="Karachi time", legend={"orientation": "h", "y": 1.12, "x": 1, "xanchor": "right"},
    )
    # The toolbar covers the title on narrow screens.
    st.plotly_chart(figure, width="stretch", config={"displayModeBar": False})


def add_bands(figure: go.Figure, categories, colours, highest: float) -> None:
    lower = 0
    for (upper, label), colour in zip(categories, colours):
        if lower >= highest:
            break
        top = min(upper, highest)
        # A sliver at the top of the chart has no room for its name.
        named = {"annotation_text": label, "annotation_position": "top left"}
        figure.add_hrect(
            y0=lower, y1=top, fillcolor=colour, opacity=0.18, line_width=0, layer="below",
            **(named if top - lower >= highest * 0.08 else {}),
        )
        lower = upper
    figure.update_yaxes(range=[0, highest])


def model_note(rows: pd.DataFrame) -> None:
    last = rows.iloc[-1]
    version = "unknown" if pd.isna(last["model_version"]) else int(last["model_version"])
    st.caption(
        f"{common.LABELS[last['metric']]}: model {last['model_name']}, version {version}. "
        "Forecast made from data up to "
        f"{common.local_text(last['origin_time_utc'])}."
    )


def past_forecasts(history: pd.DataFrame) -> None:
    """Forecasts of the last 48 hours next to what was measured."""
    st.subheader("Past forecasts against what happened")
    compared = data.compared_with_actuals(history)
    if compared.empty:
        common.no_data(history, "no forecast has an actual value yet.")
        return
    summary = data.comparison_summary(compared)
    enough = summary.loc[summary["hours"] >= data.MIN_COMPARED_HOURS]
    st.caption(
        f"Hours with an actual value, up to {common.local_text(compared['target_time_utc'].max())}, "
        f"at most {data.HISTORY_HOURS} hours back. Where several runs forecast the same hour, "
        "the newest run is used. Error is forecast minus actual; wind direction uses the "
        "shortest way round the circle (degrees)."
    )
    if enough.empty:
        st.info(
            f"Not enough actuals yet: a metric needs at least {data.MIN_COMPARED_HOURS} hours "
            f"with an actual value, the most so far is {int(summary['hours'].max())}."
        )
        return
    table = enough.rename(columns={"hours": "Hours compared", "mean_abs_error": "Mean absolute error"})
    table.index = [common.LABELS[metric] for metric in table.index]
    st.dataframe(table, width="stretch")
    short = sorted(set(summary.index) - set(enough.index))
    if short:
        st.caption("Fewer than "
                   f"{data.MIN_COMPARED_HOURS} hours with an actual, not shown: "
                   + ", ".join(common.LABELS[metric] for metric in short) + ".")
    metric = st.selectbox("Metric", list(enough.index), format_func=common.LABELS.get)
    rows = compared.loc[compared["metric"] == metric]
    figure = go.Figure()
    mode = "markers" if metric == "wind_dir" else "lines+markers"
    for column, name, colour in (("actual_value", "Actual", "#ff7f0e"), ("value", "Forecast", "#1f77b4")):
        figure.add_trace(go.Scatter(
            y=rows[column], name=name, mode=mode, hovertemplate=HOVER,
            marker={"color": colour}, line={"color": colour}, **times(rows),
        ))
    figure.update_yaxes(title_text=common.LABELS[metric])
    show(figure, f"{common.LABELS[metric]}: forecast and actual")
    st.caption(
        f"{common.LABELS[metric]}: model {rows['model_name'].iloc[-1]}, "
        f"{len(rows)} hours, mean absolute error {rows['abs_error'].mean():.2f}."
    )


common.start("24 hour forecast")
forecast, observations, history = common.load("forecast", "observations", "forecast_history")

age = data.age_hours(observations["timestamp_utc"])
if age is None:
    common.no_data(observations, "without observations the age of the data is unknown.")
elif data.is_stale(age):
    st.warning(f"The newest observation is {age:.0f} hours old, so the forecast may be out of date.")

if forecast.empty:
    common.no_data(forecast, "no forecast has been recorded.")
else:
    now = pd.Timestamp.now(tz="UTC")
    common.origin_notice(forecast["origin_time_utc"].max())
    if forecast["target_time_utc"].max() < now:
        st.warning("All the hours of this forecast are already past.")
    by_metric = {metric: rows for metric, rows in forecast.groupby("metric")}

    for metric in ("aqi", "temperature_c", "precip", "humidity_pct", "uv_index", "wind"):
        if metric == "precip":
            amount, chance = by_metric.get("precip_mm"), by_metric.get("precip_prob")
            if amount is None and chance is None:
                st.info("No data yet: no precipitation forecast.")
                continue
            figure = make_subplots(specs=[[{"secondary_y": True}]])
            if amount is not None:
                figure.add_trace(go.Bar(
                    y=amount["value"], name=common.LABELS["precip_mm"],
                    hovertemplate=HOVER, **times(amount),
                ))
                figure.update_yaxes(
                    title_text="mm", range=[0, max(1.0, amount["value"].max() * 1.2)],
                    secondary_y=False,
                )
            if chance is not None:
                figure.add_trace(line(chance, "precip_prob"), secondary_y=True)
                figure.update_yaxes(
                    title_text="%", range=[0, 100], tickmode="array",
                    tickvals=[0, 25, 50, 75, 100], showgrid=False, secondary_y=True,
                )
            show(figure, "Precipitation")
            for rows in (amount, chance):
                if rows is not None:
                    model_note(rows)
        elif metric == "wind":
            speed, direction = by_metric.get("wind_speed"), by_metric.get("wind_dir")
            if speed is None:
                st.info("No data yet: no wind speed forecast.")
                continue
            figure = go.Figure(line(speed, "wind_speed"))
            if direction is not None:
                both = speed.merge(direction[["target_time_utc", "value"]],
                                   on="target_time_utc", suffixes=("", "_dir"))
                names = both["value_dir"].map(data.compass_name)
                figure.add_trace(go.Scatter(
                    y=both["value"] + 0.6, mode="markers+text", name="Direction it blows to",
                    # A name every third hour, so they do not pile up on narrow screens.
                    text=[name if hour % 3 == 0 else "" for hour, name in enumerate(names)],
                    textposition="top center",
                    marker={"symbol": "arrow", "size": 14,
                            "angle": both["value_dir"].map(data.arrow_angle)},
                    hovertext="from " + names, hoverinfo="text",
                    x=times(both)["x"],
                ))
            figure.update_yaxes(range=[0, speed["value"].max() + 1.8], title_text="m/s")
            show(figure, "Wind")
            st.caption("Arrows point where the wind blows to; the letters say where it comes from.")
            for rows in (speed, direction):
                if rows is not None:
                    model_note(rows)
        else:
            rows = by_metric.get(metric)
            if rows is None:
                st.info(f"No data yet: no {common.LABELS[metric]} forecast.")
                continue
            figure = go.Figure(line(rows, metric))
            if metric == "aqi":
                add_bands(figure, data.AQI_CATEGORIES, AQI_COLOURS,
                          max(160, rows["value"].max() * 1.15))
            elif metric == "uv_index":
                add_bands(figure, data.UV_CATEGORIES, UV_COLOURS,
                          max(8, rows["value"].max() * 1.15))
            show(figure, common.LABELS[metric])
            model_note(rows)
            if metric == "uv_index":
                st.caption(UV_SOURCE)

    st.subheader("Numbers")
    table = data.forecast_table(forecast).rename(columns={
        **common.LABELS, "local_time": "Karachi time", "aqi_category": "AQI category",
        "uv_category": "UV category", "rain": "Rain", "wind_from": "Wind from",
    })
    st.dataframe(table, hide_index=True, width="stretch")

past_forecasts(history)

common.footer()

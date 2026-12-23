"""SHAP and LIME explanations of the champion models, read from a table."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import common
from agentweather import dashboard_data as data


DEFAULT_TOP = 15
# A LIME line that explains less than this share of the model's behaviour is flagged.
LOW_FIT_SCORE = 0.6
# Families whose SHAP values are exact (trees) or linear; anything else gets the LSTM note.
TREE_FAMILIES = ("random_forest", "hurdle_rf", "ridge")
# The explained model predicts the sine and cosine of the direction, not degrees.
LABELS = {**common.LABELS, "wind_dir": "Wind direction (sin/cos)"}
METHOD_NAMES = {
    "shap": "SHAP, whole forecast",
    "shap_wet_probability": "SHAP, chance of rain (wet probability)",
    "shap_wet_amount": "SHAP, amount of rain if wet (mm)",
    "lime": "LIME, newest forecast",
    "lime_wet_probability": "LIME, chance of rain (wet probability)",
    "lime_sin": "LIME, sine of wind direction",
    "lime_cos": "LIME, cosine of wind direction",
    "permutation_importance": "Permutation importance (used when SHAP failed)",
}


def bar_chart(rows: pd.DataFrame, title: str, unit: str, signed: bool) -> None:
    """Horizontal bars, largest at the top, in one unit."""
    rows = rows.iloc[::-1]
    colours = ["#1f77b4" if value >= 0 else "#d62728" for value in rows["importance"]] if signed else "#1f77b4"
    figure = go.Figure(go.Bar(
        x=rows["importance"], y=rows["feature"], orientation="h", marker_color=colours,
        hovertemplate="%{y}<br>%{x:.4g} " + unit + "<extra></extra>",
    ))
    figure.update_layout(
        title=title, height=max(260, 24 * len(rows) + 110),
        margin={"l": 10, "r": 10, "t": 50, "b": 10}, xaxis_title=unit, yaxis_title=None,
    )
    st.plotly_chart(figure, width="stretch", config={"displayModeBar": False})


def show_method(rows: pd.DataFrame, top: int) -> None:
    method, unit = rows["method"].iloc[0], rows["unit"].iloc[0]
    unit = "unit not recorded" if pd.isna(unit) else unit
    local = rows["scope"].iloc[0] == "local"
    shown = rows.sort_values("rank").head(top)
    title = f"{METHOD_NAMES.get(method, method)}, in {unit}"
    if not local:
        bar_chart(shown, title, unit, signed=False)
        size = rows["sample_size"].iloc[0]
        st.caption(
            f"Mean absolute effect on the forecast, in {unit}, over the last "
            f"{'unknown number of' if pd.isna(size) else int(size)} forecast hours. "
            f"Top {len(shown)} of {len(rows)} inputs."
        )
        return
    fit = rows["fit_score"].iloc[0]
    chart, score = st.columns([3, 1])
    with chart:
        bar_chart(shown, title, unit, signed=True)
    with score:
        score.metric("Fit (R squared)", "not recorded" if pd.isna(fit) else f"{fit:.2f}")
        if not pd.isna(fit) and fit < LOW_FIT_SCORE:
            st.warning("Low fit: the model is not close to a straight line here, so do not trust these weights.")
    st.caption(
        f"Signed weight of one input, in {unit}: blue raises the forecast, red lowers it, "
        "for the newest forecast hour only. The fit says how well a straight line describes "
        "the model there."
    )


def notes(rows: pd.DataFrame, metric: str, family: str | None) -> None:
    methods = set(rows["method"])
    if family not in TREE_FAMILIES:
        st.caption(
            "LSTM SHAP values are approximate (sampled gradients). Their accuracy was measured "
            "only for aqi and wind_dir, with the sum of the effects matching the model's output "
            "to a correlation of 0.96 to 0.99 and an average gap of 9 to 17 percent. "
            "Not measured for the other LSTM metrics. See docs/explainability.md."
        )
    if "lime_wet_probability" in methods:
        st.caption("LIME here explains the chance of rain, not the millimetres.")
    if {"shap_wet_probability", "shap_wet_amount"} <= methods:
        st.caption(
            "Precipitation has two SHAP charts: the chance of rain (probability) and the "
            "amount if it rains (mm). The forecast is the amount only when the chance is "
            "above the model's cut-off, otherwise 0 mm."
        )
    if metric == "wind_dir":
        st.caption("Wind direction is predicted as a sine and a cosine, so its values are in "
                   "sin/cos units, not degrees.")


common.start("Explainability")
explanations, models = common.load("explanations", "model_table")

if explanations.empty:
    common.no_data(explanations, "no SHAP or LIME explanations have been computed.")
else:
    st.info(
        "SHAP and LIME show how a model's output depends on its inputs. They describe the "
        "model, not the weather, and they are not cause and effect: an input the model leans on "
        "is not necessarily what changes the weather."
    )
    families = models.set_index("target")["family"].to_dict() if not models.empty else {}
    metrics = [m for m in LABELS if m in set(explanations["metric"])]
    metric = st.selectbox("Metric", metrics, format_func=LABELS.get)
    top = st.slider("Inputs shown per chart", 5, 30, DEFAULT_TOP)

    rows = explanations.loc[explanations["metric"] == metric]
    first = rows.iloc[0]
    st.caption(
        f"Model {first['model_name']}, version "
        f"{'unknown' if pd.isna(first['model_version']) else int(first['model_version'])}. "
        f"Explained forecast made from data up to {common.local_text(first['origin_time'])} "
        f"({data.ago_text(data.age_hours(rows['origin_time']))})."
    )
    # One chart per method and unit, so two units never share an axis.
    charts = sorted(
        rows.groupby(["method", "unit"], dropna=False),
        key=lambda item: (item[1]["scope"].iloc[0] != "global", item[0][0]),
    )
    for _, part in charts:
        show_method(part, top)
    notes(rows, metric, families.get(metric))

common.footer()

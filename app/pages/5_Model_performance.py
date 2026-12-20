"""The champion model of each target against the baseline."""

import plotly.graph_objects as go
import streamlit as st

import common
from agentweather import dashboard_data as data


common.start("Model performance")
[table] = common.load("model_table")

if table.empty:
    common.no_data(table, "there are no registered models.")
else:
    st.subheader("Champion per target")
    st.dataframe(table, hide_index=True, width="stretch")
    st.caption("Metrics are those of the training run that registered each version.")

    improvement = data.rmse_improvement(table)
    if not improvement.empty:
        st.subheader("Champion against the baseline")
        figure = go.Figure(go.Bar(
            x=[common.LABELS.get(target, target) for target in improvement.index],
            y=improvement.values,
            hovertemplate="%{x}<br>%{y:.1f} % lower RMSE<extra></extra>",
        ))
        figure.update_layout(
            height=350, yaxis_title="RMSE below the baseline (%)",
            margin={"l": 10, "r": 10, "t": 10, "b": 10},
        )
        st.plotly_chart(figure, width="stretch")

st.subheader("How to read the numbers")
st.markdown(
    "- **RMSE** is the typical size of the error in the target's own unit. "
    "Large misses count extra. Lower is better.\n"
    "- **MAE** is the average size of the error in the same unit. Lower is better.\n"
    "- **R2** compares the model with always guessing the average: 1 is perfect, "
    "0 is no better than the average, and below 0 is worse than it.\n"
    "- **Baseline** repeats the latest known value of the target for 24 hours later."
)
st.caption("RMSE and MAE cannot be compared between targets, because the units differ.")

common.footer()

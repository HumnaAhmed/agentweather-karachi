"""Placeholder until SHAP and LIME explanations are computed."""

import streamlit as st

import common


common.start("Explainability")
st.info("SHAP and LIME explanations are coming. Nothing has been computed yet.")
[table] = common.load("model_table")

st.subheader("Models that will be explained")
if table.empty:
    common.no_data(table, "there are no registered models.")
else:
    st.dataframe(
        table[["target", "model_name", "model_version", "family"]].rename(
            columns={"target": "metric"}
        ),
        hide_index=True, width="stretch",
    )

common.footer()

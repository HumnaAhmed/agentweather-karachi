"""The newest written weather report."""

import pandas as pd
import streamlit as st

import common


common.start("Weather report")
[report] = common.load("weather_report")

if report.empty:
    common.no_data(report, "no weather report has been written.")
else:
    latest = report.iloc[0]
    with st.container(border=True):
        st.subheader("Karachi weather")
        st.caption(common.local_text(latest["created_at"]))
        st.markdown(str(latest["text"]))
    provider = "an unrecorded provider" if pd.isna(latest["provider"]) else latest["provider"]
    level = latest["fallback_level"]
    if pd.isna(level):
        fallback = "Whether a fallback was used is not recorded."
    elif level > 0:
        fallback = f"A fallback was used (level {int(level)})."
    else:
        fallback = "No fallback was used."
    st.caption(f"Written by {provider}. {fallback}")

common.footer()

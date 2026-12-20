"""The exploratory figures with the findings written about each metric."""

import streamlit as st

import common
from agentweather import dashboard_data as data


common.start("Exploratory data analysis")

figures = data.eda_figures(common.DOCS / "eda")
report = common.DOCS / "eda_findings.md"
sections = data.eda_sections(report.read_text(encoding="utf-8")) if report.exists() else {}

if not figures:
    st.info("No figures were found in docs/eda.")
else:
    st.caption("Figures and findings are a fixed report from docs/eda_findings.md, not live data.")
    tabs = st.tabs([common.LABELS.get(metric, "Across metrics") for metric in figures])
    for tab, (metric, paths) in zip(tabs, figures.items()):
        with tab:
            if metric in sections:
                st.markdown(sections[metric])
            for path in paths:
                st.image(str(path), caption=path.name)

common.footer()

"""Drift events and what was done about them."""

import streamlit as st

import common


common.start("Drift")
[events] = common.load("drift_events")

if events.empty:
    common.no_data(events, "no drift checks have been recorded.")
else:
    common.show_table(events)

common.footer()

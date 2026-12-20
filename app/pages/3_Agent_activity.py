"""Alerts, agent calls and LLM calls that failed or used a fallback."""

import streamlit as st

import common
from agentweather import dashboard_data as data


SHOWN = 50

common.start("Agent activity")
alerts, calls, failures = common.load("alerts", "agent_calls", "failed_calls")

counts = data.call_counts(calls, failures)
share = counts["fallback_share"]
first, second, third = st.columns(3)
first.metric("Calls today", counts["calls"])
second.metric("Failures today", counts["failures"])
third.metric("Handled by a fallback today", "no calls" if share is None else f"{share:.0%}")
st.caption("Today is the current day in Karachi.")

st.subheader("Current alerts")
current = data.current_alerts(alerts)
if current.empty:
    st.info("No alerts in the last 24 hours.")
else:
    common.show_table(current[["level", "metric", "hours", "reason", "created_at"]])

st.subheader("Latest agent calls")
if calls.empty:
    st.info("No agent calls have been recorded yet.")
else:
    common.show_table(
        calls.head(SHOWN)[["created_at", "agent", "provider", "model", "latency_ms", "status"]]
    )

st.subheader("Failed or fallback LLM calls")
troubled = data.failed_or_fallback(calls, failures)
if troubled.empty:
    st.info("No failed or fallback calls have been recorded.")
else:
    common.show_table(troubled.head(SHOWN))

common.footer()

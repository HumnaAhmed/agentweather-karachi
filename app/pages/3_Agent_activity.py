"""Alerts, agent calls and LLM calls that failed or used a fallback."""

import streamlit as st

import common
from agentweather import dashboard_data as data


SHOWN = 50

common.start("Agent activity")
alerts, calls, failures = common.load("alerts", "agent_calls", "failed_calls")

# With no calls at all, the sections below say so; zero counts would add nothing.
if not (calls.empty and failures.empty):
    counts = data.call_counts(calls, failures)
    share = counts["fallback_share"]
    first, second, third = st.columns(3)
    first.metric("Calls today", counts["calls"])
    second.metric("Failed attempts today", counts["failed_attempts"])
    third.metric("Answered by a fallback today", "no calls" if share is None else f"{share:.0%}")
    st.caption(
        "Today in Karachi. A call is one delivered answer; a fallback is one from level 1 "
        "or higher, template included. The log does not group attempts by call."
    )

st.subheader("Current alerts")
current = data.current_alerts(alerts)
if alerts.empty:
    common.no_data(alerts, "no alerts have been recorded.")
elif current.empty:
    st.info("No alerts in the last 24 hours.")
else:
    for alert in current.itertuples():
        with st.container(border=True):
            st.markdown(f"**{alert.level.capitalize()}: {common.LABELS.get(alert.metric, alert.metric)}**")
            st.caption(f"{alert.hours}. Recorded {common.local_text(alert.created_at)}.")
            # Older alerts have one line, or none in an old snapshot.
            message = alert.message_text if isinstance(alert.message_text, str) else alert.reason
            for line in message.splitlines():
                st.text(line)

st.subheader("Latest agent calls")
if calls.empty:
    common.no_data(calls, "no agent calls have been recorded.")
else:
    st.caption("One row per attempt.")
    common.show_table(calls.head(SHOWN)[[
        "created_at", "agent", "provider", "model", "latency_ms", "status", "fallback_level",
    ]])

st.subheader("Failed or fallback LLM calls")
troubled = data.failed_or_fallback(calls, failures)
if not troubled.empty:
    common.show_table(troubled.head(SHOWN))
elif calls.empty and failures.empty:
    common.no_data(failures, "no failed or fallback calls have been recorded.")
else:
    st.info("No failed or fallback calls.")

common.footer()

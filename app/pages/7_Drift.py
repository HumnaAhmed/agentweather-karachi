"""Drift checks: each statistic next to its stored threshold, and what was done."""

import pandas as pd
import streamlit as st

import common
from agentweather import dashboard_data as data


KINDS = {
    "data_psi": "Data drift, PSI",
    "data_ks": "Data drift, KS statistic",
    "model_error_ratio": "Model drift, error ratio",
}


def verdict(row) -> str:
    if row["skipped"]:
        return "not checked"
    if pd.isna(row["triggered"]):
        return "not recorded"
    return "yes" if row["triggered"] else "no"


def checks_table(rows: pd.DataFrame) -> pd.DataFrame:
    """Statistic, its own stored threshold and whether it was triggered."""
    rows = rows.assign(skipped=data.not_enough_data(rows))
    table = pd.DataFrame({
        "Metric": rows["metric"],
        "Statistic": rows["statistic"].round(3),
        "Threshold": rows["threshold"],
        "Triggered": rows.apply(verdict, axis=1),
        "Action": rows["action"],
    })
    # Nothing was done: leave the column out so narrow screens do not scroll sideways.
    return table if (table["Action"].fillna("none") != "none").any() else table.drop(columns="Action")


def show_checks(rows: pd.DataFrame) -> None:
    # Tall enough for every row, so the table does not scroll inside the page.
    st.dataframe(checks_table(rows), hide_index=True, width="stretch",
                 height=(len(rows) + 1) * 35 + 3)


common.start("Drift")
[events] = common.load("drift_events")

if events.empty:
    common.no_data(events, "no drift checks have been recorded.")
else:
    latest = data.newest_drift_run(events)
    st.caption(
        f"Newest check: {common.local_text(latest['created_at'].iloc[0])} "
        f"({data.ago_text(data.age_hours(latest['created_at']))}), {len(latest)} statistics. "
        "The threshold is the one stored with each row when the check ran, so it can differ "
        "from the settings today."
    )
    skipped = data.not_enough_data(latest)
    triggered = latest["triggered"].fillna(False).astype(bool) & ~skipped
    first, second, third = st.columns(3)
    first.metric("Triggered", int(triggered.sum()))
    second.metric("Within threshold", int((~triggered & ~skipped).sum()))
    third.metric("Not checked (not enough data)", int(skipped.sum()))

    for kind, title in KINDS.items():
        rows = latest.loc[latest["kind"] == kind]
        if rows.empty:
            continue
        st.subheader(title)
        show_checks(rows)
        if kind == "model_error_ratio" and data.not_enough_data(rows).any():
            needs = {data.needed_amount(text) for text in rows["window_description"]} - {None}
            st.caption(
                "Not enough data: the model check was skipped for this row and has no statistic. "
                "It needs "
                + (" and ".join(sorted(needs)) if needs else "a minimum number of hours with actuals")
                + " in the ledger (a provisional minimum). In degraded mode the model check "
                "is skipped on purpose. Each row's own count is in the window text below."
            )
    others = latest.loc[~latest["kind"].isin(KINDS)]
    if not others.empty:
        st.subheader("Other checks")
        show_checks(others)

    with st.expander("Windows used by the newest check"):
        windows = latest[["kind", "metric", "window_description"]].drop_duplicates()
        common.show_table(windows)

    st.subheader("Triggered in earlier checks")
    past = events.loc[events["triggered"].fillna(False).astype(bool) & ~data.not_enough_data(events)]
    if past.empty:
        st.info("No statistic has been triggered so far.")
    else:
        common.show_table(past[["created_at", "kind", "metric", "statistic", "threshold", "action"]])

common.footer()

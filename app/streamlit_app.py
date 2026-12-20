"""Start page of the AgentWeather Karachi dashboard."""

import streamlit as st

import common
from agentweather import dashboard_data as data


common.start("AgentWeather Karachi")
st.write("Hourly weather and air-quality forecasts for Karachi. Pick a page in the sidebar.")

[observations] = common.load("observations")
if observations.empty:
    st.info("There are no observations to show yet.")
else:
    latest = observations.iloc[-1]
    age = data.age_hours(observations["timestamp_utc"])
    st.subheader("Latest observation")
    st.caption(common.local_text(latest["timestamp_utc"]))
    if data.is_stale(age):
        st.warning(f"The newest observation is {age:.0f} hours old.")
    first, second, third, fourth = st.columns(4)
    first.metric("US AQI", f"{latest['aqi']:.0f}", data.aqi_category(latest["aqi"]), delta_color="off",
                 delta_arrow="off")
    second.metric("Temperature", f"{latest['temperature_c']:.1f} C")
    third.metric("Humidity", f"{latest['humidity_pct']:.0f} %")
    fourth.metric("Wind", f"{latest['wind_speed']:.1f} m/s", data.compass_name(latest["wind_dir"]),
                  delta_color="off", delta_arrow="off")

common.footer()

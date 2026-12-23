"""Page frame shared by all pages: banner, cached loading, notes and footer."""

from pathlib import Path

import pandas as pd
import streamlit as st

from agentweather import dashboard_data as data
from agentweather.config import CITY_NAME, LATITUDE, LONGITUDE, TIMEZONE


DOCS = Path(__file__).resolve().parents[1] / "docs"

LABELS = {
    "aqi": "US AQI",
    "temperature_c": "Temperature (C)",
    "precip_mm": "Precipitation (mm)",
    "precip_prob": "Rain probability (%)",
    "humidity_pct": "Humidity (%)",
    "uv_index": "UV index",
    "wind_speed": "Wind speed (m/s)",
    "wind_dir": "Wind direction (degrees)",
}

_LOADERS = {
    "forecast": data.load_forecast,
    "observations": data.load_recent_observations,
    "alerts": data.load_alerts,
    "weather_report": data.load_weather_report,
    "agent_calls": data.load_agent_calls,
    "failed_calls": data.load_failed_calls,
    "drift_events": data.load_drift_events,
    "forecast_history": data.load_forecast_history,
    "explanations": data.load_explanations,
    "model_table": data.load_model_table,
}


@st.cache_data(ttl=600, show_spinner="Loading data")
def _load(name: str, backend: str) -> pd.DataFrame:
    return _LOADERS[name](backend=backend)


def start(title: str) -> None:
    st.set_page_config(page_title=f"{title} - AgentWeather {CITY_NAME}", layout="wide")
    st.title(title)


def load(*names: str) -> list[pd.DataFrame]:
    """The named frames from one backend, with the sample banner and any problems."""
    backend = data.requested_backend()
    if backend == data.SAMPLE:
        st.warning("SAMPLE DATA, not real forecasts")
    frames = [_load(name, backend) for name in names]
    for name, frame in zip(names, frames):
        label = name.replace("_", " ")
        if "problem" in frame.attrs:
            # Do not keep a failed read for ten minutes.
            _load.clear(name, backend)
            st.error(f"Could not read the {label} data ({frame.attrs['problem']}).")
        if "missing" in frame.attrs:
            st.warning(
                f"The {label} table has no column(s): {', '.join(frame.attrs['missing'])}."
            )
    return frames


def no_data(frame: pd.DataFrame, what: str) -> None:
    """Say that there is nothing yet; a failed read has already shown its error."""
    if "problem" not in frame.attrs:
        st.info(f"No data yet: {what}")


def local_text(value) -> str:
    """A UTC time as readable Karachi time."""
    if pd.isna(value):
        return "time not recorded"
    return data.to_local(value).strftime("%d %b %Y %H:%M") + " Karachi time"


def origin_notice(origin, what: str = "forecast") -> None:
    """When the forecast was made and how old that is; a warning, not an error, if old."""
    if pd.isna(origin):
        st.caption(f"The time the {what} was made is not recorded.")
        return
    age = data.age_hours(pd.Series([origin]))
    st.caption(f"The {what} was made from data up to {local_text(origin)} ({data.ago_text(age)}).")
    if data.is_old_forecast(age):
        st.warning(
            f"The {what} is {age:.0f} hours old. The agents should run every 3 hours; "
            f"it is flagged after {data.FORECAST_OLD_AFTER_HOURS} hours because GitHub can delay runs."
        )


def show_table(frame: pd.DataFrame) -> None:
    """A table with its UTC time columns shown in Karachi time."""
    shown = frame.copy()
    for column in data.TIME_COLUMNS:
        if column in shown:
            shown[column] = data.to_local(shown[column]).dt.strftime("%d %b %H:%M")
    shown = shown.rename(columns={"created_at": "time (Karachi)"})
    st.dataframe(shown, hide_index=True, width="stretch")


def footer() -> None:
    st.divider()
    st.caption(
        "[Weather data by Open-Meteo.com](https://open-meteo.com/) "
        "([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). "
        f"{CITY_NAME}, {LATITUDE} N, {LONGITUDE} E, time zone {TIMEZONE}."
    )

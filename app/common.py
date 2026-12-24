"""Page frame shared by all pages: banner, cached loading, notes and footer."""

import sys
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
# The hosted app installs app/requirements.txt only, not this project itself.
sys.path.append(str(ROOT / "src"))

from agentweather import dashboard_data as data  # noqa: E402
from agentweather.config import CITY_NAME, LATITUDE, LONGITUDE, TIMEZONE  # noqa: E402


DOCS = ROOT / "docs"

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


@st.cache_data(ttl=data.SNAPSHOT_CACHE_SECONDS, show_spinner="Loading data")
def _load_snapshot(name: str, location: str) -> pd.DataFrame:
    return _LOADERS[name](backend=data.SNAPSHOT)


@st.cache_data(ttl=data.SNAPSHOT_CACHE_SECONDS, show_spinner=False)
def _exported_at(location: str) -> str:
    return data.load_manifest()["exported_at"]


@st.cache_data(ttl=data.SNAPSHOT_CACHE_SECONDS, show_spinner=False)
def _degraded(location: str) -> dict | None:
    return data.load_manifest().get("degraded")


def degraded_banner() -> None:
    """Shown on every page while the snapshot comes from degraded agents runs."""
    if data.requested_backend() != data.SNAPSHOT:
        return
    try:
        info = _degraded(data.snapshot_location())
    except Exception:
        # The footer reports a manifest that cannot be read.
        return
    if info:
        st.warning(
            "Degraded mode: forecasts computed outside the Feature Store because Hopsworks "
            f"free-tier compute is exhausted. Generated {local_text(info['generated_at'])}."
        )


def start(title: str) -> None:
    st.set_page_config(page_title=f"{title} - AgentWeather {CITY_NAME}", layout="wide")
    st.title(title)
    degraded_banner()


def load(*names: str) -> list[pd.DataFrame]:
    """The named frames from one backend, with the sample banner and any problems."""
    backend = data.requested_backend()
    if backend == data.SAMPLE:
        st.warning("SAMPLE DATA, not real forecasts")
    cached, key = _load, backend
    if backend == data.SNAPSHOT:
        cached, key = _load_snapshot, data.snapshot_location()
    frames = [cached(name, key) for name in names]
    for name, frame in zip(names, frames):
        label = name.replace("_", " ")
        if "problem" in frame.attrs:
            # Do not keep a failed read for ten minutes.
            cached.clear(name, key)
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


def export_note() -> None:
    """How old the snapshot is; nothing on the other backends."""
    if data.requested_backend() != data.SNAPSHOT:
        return
    try:
        exported = pd.Timestamp(_exported_at(data.snapshot_location()))
    except Exception as error:
        st.error(f"Could not read when the data was exported ({type(error).__name__}).")
        return
    age = data.age_hours(pd.Series([exported]))
    st.caption(f"Data exported at {local_text(exported)} ({data.ago_text(age)}).")
    if age > data.SNAPSHOT_OLD_AFTER_HOURS:
        st.warning(
            f"This data is {age:.0f} hours old. New exports should arrive every few hours, "
            "so something may have stopped."
        )


def footer() -> None:
    st.divider()
    export_note()
    st.caption(
        "[Weather data by Open-Meteo.com](https://open-meteo.com/) "
        "([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). "
        f"{CITY_NAME}, {LATITUDE} N, {LONGITUDE} E, time zone {TIMEZONE}."
    )

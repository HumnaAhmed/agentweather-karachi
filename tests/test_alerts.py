import pandas as pd
import pytest

from agentweather import alerts, logstore


HOURS = pd.date_range("2026-12-20 00:00", periods=24, freq="h", tz="UTC")


def forecast(**series):
    """A synthetic 24 hour forecast; a number is repeated, a list starts the day."""
    parts = []
    for metric, values in series.items():
        if not isinstance(values, list):
            values = [values]
        values = values + [values[-1]] * (24 - len(values))
        parts.append(
            pd.DataFrame({"target_time_utc": HOURS, "metric": metric, "value": values})
        )
    return pd.concat(parts, ignore_index=True)


CALM = {
    "aqi": 60, "uv_index": 2, "temperature_c": 25, "precip_mm": 0,
    "precip_prob": 0, "wind_speed": 3,
}


def test_a_calm_day_raises_nothing():
    assert alerts.evaluate(forecast(**CALM)) == []


@pytest.mark.parametrize(
    "value, level",
    [(100.4, None), (100.5, "info"), (150, "info"), (151, "warning"), (201, "severe")],
)
def test_aqi_levels(value, level):
    found = alerts.evaluate(forecast(aqi=value))
    assert [a["level"] for a in found] == ([level] if level else [])


@pytest.mark.parametrize(
    "value, level", [(5.4, None), (6, "info"), (8, "warning"), (11, "severe")]
)
def test_uv_levels(value, level):
    found = alerts.evaluate(forecast(uv_index=value))
    assert [a["level"] for a in found] == ([level] if level else [])


@pytest.mark.parametrize(
    "value, level",
    [(34.5, None), (34.6, "info"), (35.7, "warning"), (37.3, "severe"),
     (15.3, None), (15.2, "info"), (14.5, "warning"), (12.6, "severe")],
)
def test_heat_and_cold(value, level):
    found = alerts.evaluate(forecast(temperature_c=value))
    assert [a["level"] for a in found] == ([level] if level else [])


@pytest.mark.parametrize(
    "value, level", [(5.4, None), (5.5, "info"), (5.9, "warning"), (6.5, "severe")]
)
def test_strong_wind(value, level):
    found = alerts.evaluate(forecast(wind_speed=value))
    assert [a["level"] for a in found] == ([level] if level else [])


@pytest.mark.parametrize(
    "amount, chance, level",
    [(1.0, 64, "info"), (7.0, 90, "warning"), (16.0, 90, "severe"),
     (16.0, 63, None), (0.9, 100, None)],
)
def test_heavy_rain_needs_amount_and_probability(amount, chance, level):
    found = alerts.evaluate(forecast(precip_mm=amount, precip_prob=chance))
    assert [a["level"] for a in found] == ([level] if level else [])


def test_rain_amount_and_probability_must_be_in_the_same_hour():
    assert alerts.evaluate(forecast(precip_mm=[5, 0], precip_prob=[0, 90])) == []
    assert alerts.evaluate(forecast(precip_mm=5)) == []


def test_the_record_gives_peak_hours_and_reason():
    [alert] = alerts.evaluate(forecast(aqi=[60, 160, 170, 120, 60]), created_at=5)
    assert alert["level"] == "warning"
    assert (alert["peak_value"], alert["threshold"], alert["created_at"]) == (170, 151, 5)
    assert alert["first_hour"] == int(HOURS[1].timestamp())
    assert alert["last_hour"] == int(HOURS[2].timestamp())
    assert alert["hours"] == "Sun 06:00 to Sun 07:00"
    assert alert["reason"] == (
        "US AQI reaches 170; the warning limit is 151 or higher (Unhealthy)."
    )
    assert len(logstore.to_frame("alert_log", [alert])) == 1


def test_missing_values_are_ignored():
    assert alerts.evaluate(forecast(aqi=float("nan"), wind_speed=3)) == []


@pytest.mark.parametrize("key, rule", [
    (f"{rule.metric}_cold" if rule.below else rule.metric, rule) for rule in alerts.RULES
])
@pytest.mark.parametrize("step, level", list(enumerate(alerts.LEVELS)))
def test_template_has_all_three_audiences_for_every_rule_and_level(key, rule, step, level):
    series = {rule.metric: rule.limits[step]}
    if rule.metric == "precip_mm":
        series["precip_prob"] = 90
    (alert,) = alerts.evaluate(forecast(**series))
    assert alert["level"] == level
    lines = alert["message_text"].split("\n")
    assert [line.split(":")[0] for line in lines] == list(alerts.AUDIENCES)
    public, sensitive, workers = alerts.ADVICE[key][level]
    assert alert["reason"] in lines[0] and lines[0].endswith(public)
    assert lines[1].endswith(sensitive) and lines[2].endswith(workers)


@pytest.mark.parametrize("series, shown", [
    ({"temperature_c": 36.4327}, "Heat: temperature reaches 36.4 C;"),
    ({"temperature_c": 14.3272}, "Cold: temperature reaches 14.3 C;"),
    ({"wind_speed": 6.1234}, "Strong wind: wind speed reaches 6.1 m/s;"),
    ({"precip_mm": 7.5678, "precip_prob": 90}, "Heavy rain: hourly rain reaches 7.6 mm;"),
    ({"aqi": 170.4}, "US AQI reaches 170;"),
    ({"uv_index": 8.4}, "UV index reaches 8;"),
])
def test_numbers_in_the_reason_are_rounded_for_reading(series, shown):
    alert = alerts.evaluate(forecast(**series))[0]
    assert shown in alert["reason"] and shown.split(" reaches ")[0] in alert["message_text"]
    assert "0000" not in alert["reason"] and "9999" not in alert["reason"]


def test_rounding_the_text_does_not_change_the_value_or_the_limit():
    [alert] = alerts.evaluate(forecast(temperature_c=36.4327))
    assert alert["peak_value"] == 36.4327 and alert["threshold"] == 35.7
    assert alerts.evaluate(forecast(temperature_c=34.59)) == []

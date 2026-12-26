import numpy as np
import pandas as pd
import pytest

from agentweather import logstore
from agentweather.agents import alert_agent, report_agent
from agentweather.config import TARGET_COLUMNS
from agentweather.llm.client import Generation
from tests.agent_fakes import NOW, make_deps


def forecast(**overrides) -> pd.DataFrame:
    times = pd.date_range("2026-12-22 13:00", periods=24, freq="h", tz="UTC")
    base = {"aqi": 80.0, "temperature_c": 25.0, "precip_mm": 0.0, "precip_prob": 5.0,
            "humidity_pct": 50.0, "uv_index": 3.0, "wind_speed": 3.0, "wind_dir": 270.0}
    base |= overrides
    parts = [pd.DataFrame({"target_time_utc": times, "metric": m,
                           "value": np.resize(np.atleast_1d(base[m]), 24).astype(float),
                           "model_name": f"karachi_{m}", "model_version": 1,
                           "origin_time_utc": times[0] - pd.Timedelta(hours=1)})
             for m in TARGET_COLUMNS]
    return pd.concat(parts, ignore_index=True)


def failing_generate(prompt, agent_name, purpose, fallback_text):
    return Generation(fallback_text, "template", "template", 3)


def fixed(text, level=0):
    return lambda prompt, agent, purpose, fallback: Generation(text, "groq", "model-a", level)


SMOG = dict(aqi=np.r_[np.full(20, 80.0), np.full(4, 180.0)])


def test_no_alerts_means_no_llm_call_and_no_rows():
    deps = make_deps(generate=lambda *a: (_ for _ in ()).throw(AssertionError("called")))
    out = alert_agent.run({"forecast": forecast()}, deps)
    assert out == {"alerts": []} and deps.log.rows["alert_log"] == []


def answer(public="Air will be unhealthy, AQI up to 180.", sensitive="Stay indoors.",
           workers="Take more breaks.", number=1) -> str:
    return (f"{number}. Public: {public}\n{number}. Sensitive groups: {sensitive}\n"
            f"{number}. Outdoor workers: {workers}")


def test_alerts_are_worded_by_one_call_and_keep_the_rule_reason():
    calls = []

    def generate(prompt, agent, purpose, fallback):
        calls.append(prompt)
        return Generation(answer(), "groq", "a", 0)

    deps = make_deps(generate=generate)
    out = alert_agent.run({"forecast": forecast(**SMOG)}, deps)
    assert len(calls) == 1 and len(out["alerts"]) == 1
    (row,) = deps.log.rows["alert_log"]
    assert row["message_text"] == (
        "Public: Air will be unhealthy, AQI up to 180.\n"
        "Sensitive groups: Stay indoors.\n"
        "Outdoor workers: Take more breaks."
    )
    assert row["reason"].startswith("US AQI reaches 180")
    logstore.to_frame("alert_log", [row])


def test_all_providers_failing_stores_the_template_text():
    deps = make_deps(generate=failing_generate)
    alert_agent.run({"forecast": forecast(**SMOG)}, deps)
    (row,) = deps.log.rows["alert_log"]
    assert row["message_text"].startswith("Public: Warning: US AQI reaches 180")


@pytest.mark.parametrize("text", [
    answer().rsplit("\n", 1)[0],                      # no outdoor workers line
    answer().replace("Sensitive groups", "Others"),   # wrong label
    answer(sensitive="Stay in for 3 hours."),         # number not in the facts
    answer(workers="Take more breaks and"),           # cut off
])
def test_an_unusable_answer_stores_the_template(text):
    deps = make_deps(generate=fixed(text))
    alert_agent.run({"forecast": forecast(**SMOG)}, deps)
    (row,) = deps.log.rows["alert_log"]
    assert row["message_text"].startswith("Public: Warning: US AQI reaches 180")
    assert "Sensitive groups: " in row["message_text"]
    assert deps.log.rows["agent_failure_log"][0]["error"] == "WordingMismatch"


def test_wrong_number_of_lines_falls_back_and_logs_a_failure():
    deps = make_deps(generate=fixed("Everything is fine."))
    alert_agent.run({"forecast": forecast(**SMOG)}, deps)
    assert deps.log.rows["alert_log"][0]["message_text"].endswith("."), "template kept"
    assert "US AQI reaches" in deps.log.rows["alert_log"][0]["message_text"]
    assert deps.log.rows["agent_failure_log"][0]["error"] == "WordingMismatch"


def test_no_forecast_skips_alert_and_report_with_a_note():
    deps = make_deps()
    assert "no forecast" in alert_agent.run({}, deps)["problems"][0]
    assert "no forecast" in report_agent.run({}, deps)["problems"][0]


def test_template_report_is_numeric_and_passes_its_own_check():
    text = report_agent.template_text(forecast(), [])
    assert report_agent.sanity_problem(text) is None
    assert "25.0 to 25.0 C" in text and "Alerts: none." in text


def test_report_uses_the_model_text_when_it_is_sane():
    good = ("Karachi will be mild with temperatures near 25 degrees and clear skies. "
            "Air quality stays moderate with an AQI around 80, no rain is expected, and "
            "winds will be light at about 3 metres per second from the west. UV peaks at 3.") * 1
    deps = make_deps(generate=fixed(good))
    out = report_agent.run({"forecast": forecast(), "alerts": []}, deps)
    assert out["report"]["text"] == good and out["report"]["provider"] == "groq"
    logstore.to_frame("weather_report_log", [out["report"]])
    assert out["report"]["forecast_origin_time"] == int(pd.Timestamp("2026-12-22 12:00", tz="UTC").timestamp())


def test_all_providers_failing_gives_the_template_report():
    deps = make_deps(generate=failing_generate)
    out = report_agent.run({"forecast": forecast(), "alerts": []}, deps)
    assert out["report"]["provider"] == "template" and out["report"]["fallback_level"] == 3
    assert deps.log.rows["agent_failure_log"] == []


def test_sanity_check_rejects_the_text_and_logs_it_as_a_failure():
    for bad in ["", "Short.", "Fine {temperature} here " * 20, "x" * 3000, "No digits at all " * 20]:
        assert report_agent.sanity_problem(bad)
        deps = make_deps(generate=fixed(bad))
        out = report_agent.run({"forecast": forecast(), "alerts": []}, deps)
        assert out["report"]["provider"] == "template"
        (failure,) = deps.log.rows["agent_failure_log"]
        assert failure["error"].startswith("SanityCheckFailed") and failure["purpose"] == "report_sanity"


def test_numbers_check_allows_rounding_and_rejects_invented_numbers():
    facts_text = "Temperature: 16.1 to 26.8 C. Wind 2.2 to 2.7 m/s. Hours Tue 10:00 to Wed 09:00."
    assert report_agent.sanity_problem("x" * 250 + " 16 and 27 C, 2.7 m/s at 9:00 in 24 hours", facts_text) is None
    reason = report_agent.sanity_problem("x" * 250 + " 31 C", facts_text)
    assert reason == "number 31 is not in the given facts"
    assert report_agent.unsupported_number("26.9", facts_text) == "26.9"


def test_clean_model_text_is_used_and_an_invented_number_is_replaced():
    clean = ("Karachi will be mild with temperatures near 25 degrees and clear skies. "
             "Air quality stays moderate with an AQI around 80, no rain is expected, and "
             "winds will be light at about 3 metres per second from the west. UV peaks at 3.")
    out = report_agent.run({"forecast": forecast(), "alerts": []}, make_deps(generate=fixed(clean)))
    assert out["report"]["provider"] == "groq"

    invented = clean.replace("near 25 degrees", "near 31 degrees")
    deps = make_deps(generate=fixed(invented))
    out = report_agent.run({"forecast": forecast(), "alerts": []}, deps)
    assert out["report"]["provider"] == "template"
    (failure,) = deps.log.rows["agent_failure_log"]
    assert failure["error"] == "SanityCheckFailed: number 31 is not in the given facts"
    assert "31" in failure["response"]


def test_the_prompt_forbids_greetings_time_of_day_and_trends():
    prompt = report_agent.prompt_text(forecast(), [])
    for phrase in ("Do not greet", "time of day", "trends", "do not add any number"):
        assert phrase in prompt


def test_the_prompt_calls_future_values_forecast_never_observed():
    prompt = report_agent.prompt_text(forecast(), [])
    assert "call it forecast or expected, never recorded, observed or measured" in prompt
    assert "Only a value that is named as the latest observation may be called observed" in prompt


def test_the_numbers_check_accepts_the_rounded_alert_numbers():
    series = dict(temperature_c=np.r_[np.full(20, 25.0), np.full(4, 36.4327)])
    [alert] = alert_agent.rules.evaluate(forecast(**series))
    assert "36.4 C" in alert["reason"]
    answer = "\n".join(f"1. {label}: Heat reaches 36.4 C, so take care." for label in alert_agent.rules.AUDIENCES)
    assert alert_agent.parse_lines(answer, [alert]) is not None
    rounded_again = answer.replace("36.4", "36")
    assert alert_agent.parse_lines(rounded_again, [alert]) is not None
    assert alert_agent.parse_lines(answer.replace("36.4", "36.5"), [alert]) is None
    # The report gets the same rounded reason in its facts.
    facts_text = "\n".join(report_agent.facts(forecast(**series), [alert]))
    assert report_agent.unsupported_number("Heat reaches 36.4 C.", facts_text) is None

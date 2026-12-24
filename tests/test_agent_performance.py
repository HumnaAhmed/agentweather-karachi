import pandas as pd
import pytest

from scripts import agent_performance as perf


def at(text):
    return pd.Timestamp(text, tz="UTC")


def calls(rows):
    return pd.DataFrame(rows, columns=["created_at", "agent", "provider", "model", "latency_ms",
                                       "status", "fallback_level"]).assign(created_at=lambda t: t["created_at"].map(at))


CALLS = calls([
    ["2026-12-23 10:00", "alert_agent", "groq", "openai/gpt-oss-120b", 400, "success", 0],
    ["2026-12-23 10:00", "report_agent", "groq", "openai/gpt-oss-120b", 600, "success", 0],
    ["2026-12-23 13:00", "alert_agent", "groq", "openai/gpt-oss-120b", 100, "failed", 0],
    ["2026-12-23 13:00", "alert_agent", "groq", "openai/gpt-oss-20b", 800, "success", 1],
    ["2026-12-23 16:00", "alert_agent", "template", "template", 0, "fallback_template", 3],
    ["2026-12-23 16:00", "report_agent", "template", "template", 0, "fallback_template", 3],
])


def test_share_always_shows_the_sample_size():
    assert perf.share(5, 8) == "62.5% (5 of 8)"
    assert perf.share(0, 0) == "no data (0 of 0)"


def test_llm_counts_calls_failures_and_levels():
    text = "\n".join(perf.llm_section(CALLS))
    assert "Attempts logged: 6" in text
    assert "Calls (delivered answers): 5: success 3, fallback_template 2" in text
    assert "Failed attempts: 1 of 6" in text
    assert "| 0 | 40.0% (2 of 5) |" in text and "| 1 | 20.0% (1 of 5) |" in text and "| 3 | 40.0% (2 of 5) |" in text
    # Latency of the first model is of its two successes: 400 and 600 ms.
    assert "| openai/gpt-oss-120b | 3 | 2 | 1 | 0 | 0.50 s (n=2) |" in text


def test_latency_without_successes_says_so():
    assert perf.seconds(pd.Series([], dtype=float), 50) == "no data (n=0)"


def test_failures_are_grouped_by_category_newest_first():
    failed = pd.DataFrame({
        "created_at": [at("2026-12-22 08:00"), at("2026-12-22 09:00"), at("2026-12-22 09:00")],
        "agent": ["alert_agent", "report_agent", "report_agent"],
        "model": ["m", "m", "template"], "status": ["failed", "failed", "fallback_template"],
        "error": ["HTTPError", "SanityCheckFailed: number 31 is not in the given facts", None],
    })
    text = "\n".join(perf.failure_section(failed))
    assert "Failed attempts in the snapshot: 2" in text and "also holds 1 template rows" in text
    assert "| SanityCheckFailed | 1 of 2 |" in text and "| HTTPError | 1 of 2 |" in text
    assert text.index("| 2026-12-22 09:00") < text.index("| 2026-12-22 08:00")


def alerts(rows):
    return pd.DataFrame(rows, columns=["created_at", "level", "metric", "hours", "reason"]).assign(
        created_at=lambda t: t["created_at"].map(at))


def test_alert_wording_comes_from_the_matching_call():
    table = alerts([
        ["2026-12-23 10:00:01", "info", "aqi", "Wed 15:00", "x"],      # LLM call at 10:00
        ["2026-12-23 16:00:00", "info", "aqi", "Wed 15:00", "x"],      # template call at 16:00
        ["2026-12-23 20:00:00", "info", "aqi", "Wed 15:00", "x"],      # no call near
    ])
    assert perf.alert_wording(table, CALLS).tolist() == ["LLM", "template", "unknown"]


def test_alert_text_is_turned_into_a_utc_window():
    # Created Wednesday 23 Dec 2026 18:53 UTC = 23:53 in Karachi.
    row = alerts([["2026-12-23 18:53", "info", "aqi", "Wed 23:00 to Thu 22:00",
                   "US AQI reaches 126; the info limit is 101 or higher (Unhealthy for Sensitive Groups)."]]).iloc[0]
    window = perf.parse_alert(row)
    assert window["limit"] == 101 and not window["below"]
    assert window["start"] == at("2026-12-23 18:00") and window["end"] == at("2026-12-24 17:00")
    cold = alerts([["2026-12-23 18:53", "warning", "temperature_c", "Thu 06:00 to Thu 08:00",
                    "Cold: temperature reaches 13.6 C; the warning limit is 14.5 C or lower."]]).iloc[0]
    window = perf.parse_alert(cold)
    assert window["below"] and window["start"] == at("2026-12-24 01:00")


def test_unreadable_alert_text_is_not_checkable():
    row = alerts([["2026-12-23 18:53", "info", "aqi", "sometime", "no limit here"]]).iloc[0]
    assert perf.parse_alert(row) is None
    assert perf.check_alert(row, {}, None, None)["result"] == "not checkable"


def history(metric, start, values):
    times = pd.date_range(at(start), periods=len(values), freq="h")
    return pd.DataFrame({"metric": metric, "target_time_utc": times, "actual_value": values})


def test_hits_misses_and_what_cannot_be_checked_yet():
    # Window Wed 15:00 to 17:00 Karachi = 10:00 to 12:00 UTC.
    table = alerts([
        ["2026-12-23 09:30", "info", "aqi", "Wed 15:00 to Wed 17:00", "x; the info limit is 101 or higher"],
        ["2026-12-23 09:30", "info", "wind_speed", "Wed 15:00 to Wed 17:00", "x; the info limit is 5.5 m/s or higher"],
        ["2026-12-23 09:30", "info", "uv_index", "Wed 15:00 to Wed 17:00", "x; the info limit is 6 or higher"],
        ["2026-12-23 09:30", "warning", "temperature_c", "Wed 15:00 to Wed 17:00", "Cold: x; the warning limit is 14.5 C or lower"],
    ])
    frame = pd.concat([
        history("aqi", "2026-12-23 10:00", [99.6, 90.0, 80.0]),          # 99.6 rounds to 100: below 101
        history("wind_speed", "2026-12-23 10:00", [3.0, 5.6, 3.0]),       # reaches 5.5: hit
        history("uv_index", "2026-12-23 10:00", [2.0]),                   # one of three hours so far
        history("temperature_c", "2026-12-23 10:00", [20.0, 14.0, 20.0]), # 14.0 is at or below 14.5: hit
    ])
    actuals = perf.actual_values(frame.assign(origin_time_utc=pd.NaT))
    first, last = at("2026-12-23 10:00"), at("2026-12-23 12:00")
    results = [perf.check_alert(row, actuals, first, last)["result"] for _, row in table.iterrows()]
    assert results == ["miss", "hit", "not checkable", "hit"]
    assert perf.check_alert(table.iloc[2], actuals, first, last)["why"] == "window not fully observed yet"


def test_a_window_before_the_actuals_is_said_so():
    table = alerts([["2026-12-20 09:30", "info", "aqi", "Sun 15:00", "x; the info limit is 101 or higher"]])
    actuals = perf.actual_values(history("aqi", "2026-12-23 10:00", [120.0]).assign(origin_time_utc=pd.NaT))
    result = perf.check_alert(table.iloc[0], actuals, at("2026-12-23 10:00"), at("2026-12-23 10:00"))
    assert result["result"] == "not checkable" and "before the snapshot" in result["why"]


def test_too_few_alerts_gives_no_conclusion():
    table = alerts([["2026-12-23 09:30", "info", "aqi", "Wed 15:00", "x; the info limit is 101 or higher"]])
    frame = history("aqi", "2026-12-23 10:00", [120.0]).assign(origin_time_utc=pd.NaT)
    text = "\n".join(perf.quality_section(table, frame))
    assert "| hit | 100.0% (1 of 1) |" in text
    assert "Too few checked alerts (1; at least 10 wanted)" in text
    assert "were hits" not in text


def test_reports_count_sanity_rejections_from_the_failure_log():
    answers = calls([
        ["2026-12-23 10:00", "report_agent", "groq", "m", 500, "success", 0],
        ["2026-12-23 13:00", "report_agent", "groq", "m", 500, "success", 0],
        ["2026-12-23 16:00", "report_agent", "template", "template", 0, "fallback_template", 3],
        ["2026-12-23 16:00", "alert_agent", "groq", "m", 500, "success", 0],
    ])
    failed = pd.DataFrame({"agent": ["report_agent"], "error": ["SanityCheckFailed: number 31"]})
    text = "\n".join(perf.report_section(pd.DataFrame({"x": [1]}), answers, failed))
    assert "Reports in the snapshot: 1" in text
    assert "accepted by the sanity check: 33.3% (1 of 3)" in text
    assert "Rejected by the sanity check and replaced by the template: 33.3% (1 of 3)" in text
    assert "Template in total: 66.7% (2 of 3)" in text


def test_drift_counts_types_thresholds_and_training_requests():
    events = pd.DataFrame({
        "created_at": [at("2026-12-23 10:00")] * 4,
        "kind": ["data_psi", "data_psi", "model_error_ratio", "model_error_ratio"],
        "metric": ["aqi", "aqi", "aqi", "aqi"],
        "threshold": [7.108, 9.022, 1.9, 1.9],
        "triggered": [False, True, False, False],
        "window_description": ["recent", "recent", "not enough data: 19 of 24 hours", "ok"],
        "action": ["none", "train_requested", "none", "none"],
    })
    text = "\n".join(perf.drift_section(events))
    assert "| data | 2 | 1 | 0 |" in text and "| model | 2 | 0 | 1 |" in text
    assert "| data_psi | aqi | 2 | 1 | 7.108, 9.022 |" in text
    assert "Requested training: 25.0% (1 of 4)" in text


def test_empty_tables_do_not_break_the_report():
    empty_calls = calls([])
    assert "Calls (delivered answers): 0" in "\n".join(perf.llm_section(empty_calls))
    assert "No failed attempts" in "\n".join(perf.failure_section(pd.DataFrame(
        columns=["created_at", "agent", "model", "status", "error"])))
    assert "No alerts in the snapshot" in "\n".join(perf.alert_section(alerts([]), empty_calls))
    assert "No drift rows" in "\n".join(perf.drift_section(pd.DataFrame(columns=["created_at"])))


def test_the_test_row_is_dropped(monkeypatch):
    text = "created_at,agent\n2000-01-01 00:00:00+00:00,test\n2026-12-23 10:00:00+00:00,real\n"
    monkeypatch.setattr(perf, "git", lambda *arguments: text)
    assert perf.read_csv("agent_calls")["agent"].tolist() == ["real"]

import numpy as np
import pandas as pd
import pytest

from agentweather import logstore
from agentweather.agents import drift_agent as da
from agentweather.agents import drift_config as config
from agentweather.agents.logbuffer import LogBuffer
from agentweather.config import TARGET_COLUMNS
from tests.agent_fakes import NOW, empty_drift_log, make_deps

NOW_EPOCH = int(NOW.timestamp())


def history(shift: float = 0.0, hours: int = 336) -> pd.DataFrame:
    """Two weeks of noise; the last week is moved by ``shift`` standard deviations."""
    rng = np.random.default_rng(1)
    times = pd.date_range(end=pd.Timestamp("2026-12-22 12:00", tz="UTC"), periods=hours, freq="h")
    data = {name: rng.normal(50, 5, hours) for name in (*TARGET_COLUMNS, "pm2_5_ug_m3", "pm10_ug_m3")}
    data["wind_dir"] = rng.uniform(0, 360, hours)
    for name in data:
        if name != "wind_dir":
            data[name][-168:] += shift * 5
    return pd.DataFrame({"timestamp_utc": times, **data})


def ledger(error: float, hours: int = 48, errors: dict | None = None) -> pd.DataFrame:
    rows = []
    for metric in TARGET_COLUMNS:
        error_here = (errors or {}).get(metric, error)
        for hour in range(hours):
            target = NOW_EPOCH - 3600 * (hour + 1)
            rows.append(dict(forecast_id=len(rows) + 10, created_at=1, updated_at=1,
                             origin_time_utc=target - 86400, target_time_utc=target,
                             horizon_hours=24, metric=metric, value=50.0, model_name="m",
                             model_version=1, actual_value=50.0 + error_here, abs_error=abs(error_here)))
    return pd.DataFrame(rows)


def run(features, ledger_frame, **overrides):
    overrides.setdefault("validation_rmse", lambda target: (1.0, "fake registry"))
    deps = make_deps(**overrides)
    out = da.run({"features": features, "ledger": ledger_frame}, deps)
    return out, deps


@pytest.fixture(autouse=True)
def provisional_switch(monkeypatch):
    monkeypatch.setattr(config, "DRIFT_TRAIN_ENABLED", True)


def test_no_drift_writes_untriggered_rows_for_every_feature_and_target():
    out, deps = run(history(0.0), ledger(0.5))
    rows = deps.log.rows["drift_log"]
    assert len(rows) == 11 + 11 + 8
    assert not any(r["triggered"] for r in rows) and out["train_needed"] is False
    assert {r["action"] for r in rows} == {"none"}
    logstore.to_frame("drift_log", rows)


def test_shifted_inputs_trigger_and_ask_for_training():
    out, deps = run(history(3.0), ledger(0.5))
    hit = [r for r in deps.log.rows["drift_log"] if r["triggered"] and r["kind"].startswith("data")]
    assert hit and out["train_needed"] is True
    assert {r["action"] for r in hit} == {"train_requested"}


def test_large_model_error_triggers_the_error_ratio():
    out, deps = run(history(0.0), ledger(error=20.0))
    model = [r for r in deps.log.rows["drift_log"] if r["kind"] == "model_error_ratio"]
    assert all(r["triggered"] for r in model) and out["train_needed"] is True
    assert model[0]["statistic"] == pytest.approx(20.0)


def test_switch_off_logs_the_trigger_but_never_sets_train_needed(monkeypatch):
    monkeypatch.setattr(config, "DRIFT_TRAIN_ENABLED", False)
    out, deps = run(history(3.0), ledger(20.0))
    rows = deps.log.rows["drift_log"]
    assert any(r["triggered"] for r in rows) and out["train_needed"] is False
    assert all(r["action"] != "train_requested" for r in rows)
    assert any("switched off" in r["action"] for r in rows if r["triggered"])


def request_log(hours_ago: float) -> pd.DataFrame:
    log = empty_drift_log()
    log.loc[0] = {"event_id": 1, "created_at": NOW_EPOCH - int(hours_ago * 3600),
                  "action": config.TRAIN_ACTION}
    return log


def test_cooldown_blocks_a_second_request_and_expires():
    out, deps = run(history(3.0), ledger(0.5), read_drift_log=lambda since: request_log(2))
    assert out["train_needed"] is False
    assert any("no training" in r["action"] for r in deps.log.rows["drift_log"] if r["triggered"])
    out, _ = run(history(3.0), ledger(0.5), read_drift_log=lambda since: request_log(30))
    assert out["train_needed"] is True


def test_too_few_actuals_gives_a_not_enough_data_row_not_a_number():
    out, deps = run(history(0.0), ledger(0.5, hours=5))
    model = [r for r in deps.log.rows["drift_log"] if r["kind"] == "model_error_ratio"]
    assert len(model) == 8
    assert all(np.isnan(r["statistic"]) and not r["triggered"] and "not enough data" in r["window_description"]
               for r in model)


def test_missing_validation_rmse_is_said_so():
    out, deps = run(history(0.0), ledger(0.5), validation_rmse=lambda t: (None, "registry unreachable"))
    model = [r for r in deps.log.rows["drift_log"] if r["kind"] == "model_error_ratio"]
    assert all("no validation RMSE (registry unreachable)" in r["window_description"] for r in model)


def test_short_feature_history_is_reported_not_guessed():
    out, deps = run(history(0.0, hours=100), ledger(0.5))
    data = [r for r in deps.log.rows["drift_log"] if r["kind"].startswith("data")]
    assert len(data) == 2 and all("not enough data" in r["window_description"] for r in data)


def test_event_ids_are_unique_within_a_buffer():
    log = LogBuffer()
    log.add("drift_log", [{"event_id": 5}, {"event_id": 5}])
    log.add("drift_log", [{"event_id": 5}])
    assert sorted(r["event_id"] for r in log.rows["drift_log"]) == [5, 6, 7]


def test_log_only_targets_are_logged_but_never_ask_for_training():
    big = {metric: 0.5 for metric in TARGET_COLUMNS} | {"precip_mm": 30.0, "precip_prob": 30.0}
    out, deps = run(history(0.0), ledger(0.5, errors=big))
    rain = [r for r in deps.log.rows["drift_log"]
            if r["kind"] == "model_error_ratio" and r["metric"] in ("precip_mm", "precip_prob")]
    assert all(r["triggered"] for r in rain)
    assert {r["action"] for r in rain} == {"triggered; logged only, this target never requests training"}
    assert out["train_needed"] is False


def test_another_target_still_asks_when_a_log_only_target_also_triggers():
    big = {metric: 0.5 for metric in TARGET_COLUMNS} | {"precip_mm": 30.0, "aqi": 30.0}
    out, deps = run(history(0.0), ledger(0.5, errors=big))
    actions = {r["metric"]: r["action"] for r in deps.log.rows["drift_log"] if r["kind"] == "model_error_ratio"}
    assert out["train_needed"] is True
    assert actions["aqi"] == "train_requested" and "logged only" in actions["precip_mm"]


def test_chosen_thresholds_and_the_switch(monkeypatch):
    monkeypatch.undo()
    import re
    from pathlib import Path

    source = Path(config.__file__).read_text(encoding="utf-8")
    assert re.search(r"^DRIFT_TRAIN_ENABLED = False$", source, re.MULTILINE)
    assert config.ERROR_RATIO_LOG_ONLY == ("precip_mm", "precip_prob")
    assert config.PSI_LIMITS["aqi"] == 9.022 and config.PSI_LIMITS["uv_index"] == 0.299
    assert config.KS_LIMITS["wind_dir_cos"] == 0.571 and config.KS_LIMITS["pm10_ug_m3"] == 0.788
    assert config.ERROR_RATIO_LIMITS["wind_speed"] == 1.526 and config.ERROR_RATIO_LIMITS["precip_mm"] == 17.427
    assert set(config.PSI_LIMITS) == set(config.KS_LIMITS) and len(config.PSI_LIMITS) == 11
    assert set(config.ERROR_RATIO_LIMITS) == set(TARGET_COLUMNS)
    assert source.count("Chosen by Humna") == 3 and "provisional" not in source.lower().replace("provisional: one day", "")


def test_triggered_rows_print_a_github_warning_and_do_not_fail_the_run(capsys):
    out, deps = run(history(0.0), ledger(0.5, errors={"aqi": 30.0}))
    lines = [line for line in capsys.readouterr().out.splitlines() if line.startswith("::warning")]
    assert len(lines) == 1
    assert "aqi model_error_ratio error_ratio" in lines[0] and "is over its threshold" in lines[0]
    assert out["train_needed"] is True and "problems" in out and out["problems"] == []


def test_no_warning_line_when_nothing_is_triggered(capsys):
    run(history(0.0), ledger(0.5))
    assert "::warning" not in capsys.readouterr().out

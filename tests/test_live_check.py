import importlib.util
from pathlib import Path

from agentweather.sources._common import empty_frame


SCRIPT_PATH = Path(__file__).parents[1] / "scripts" / "live_check.py"
SPEC = importlib.util.spec_from_file_location("agentweather_live_check", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
live_check = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(live_check)


def test_live_check_prints_only_rows_and_columns(monkeypatch, capsys):
    monkeypatch.setattr(live_check, "fetch_open_meteo", empty_frame)

    live_check.main()

    output = capsys.readouterr().out
    expected_columns = list(empty_frame().columns)
    assert f"Open-Meteo: 0 rows; columns={expected_columns}" in output
    assert len(output.splitlines()) == 1

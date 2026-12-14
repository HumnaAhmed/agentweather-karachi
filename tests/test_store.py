import pytest

from agentweather import store


def test_missing_hopsworks_variable_raises_without_exposing_values(monkeypatch):
    marker = "must-not-appear-in-error"
    monkeypatch.setenv("HOPSWORKS_PROJECT", "")
    monkeypatch.setenv("HOPSWORKS_API_KEY", marker)

    with pytest.raises(store.HopsworksConfigurationError) as error:
        store.login()

    assert "HOPSWORKS_PROJECT" in str(error.value)
    assert marker not in str(error.value)


def test_login_uses_saas_default_when_host_is_unset(monkeypatch):
    calls = []

    def fake_login(**kwargs):
        calls.append(kwargs)
        return "fake-project"

    monkeypatch.setenv("HOPSWORKS_API_KEY", "test-api-key")
    monkeypatch.setenv("HOPSWORKS_PROJECT", "test-project")
    monkeypatch.delenv("HOPSWORKS_HOST", raising=False)
    monkeypatch.setattr(store.hopsworks, "login", fake_login)

    result = store.login()

    assert result == "fake-project"
    assert calls == [
        {
            "project": "test-project",
            "api_key_value": "test-api-key",
        }
    ]


def test_login_passes_custom_host_and_port_when_configured(monkeypatch):
    calls = []

    def fake_login(**kwargs):
        calls.append(kwargs)
        return "fake-project"

    monkeypatch.setenv("HOPSWORKS_API_KEY", "test-api-key")
    monkeypatch.setenv("HOPSWORKS_PROJECT", "test-project")
    monkeypatch.setenv("HOPSWORKS_HOST", "custom.example.test")
    monkeypatch.setattr(store.hopsworks, "login", fake_login)

    store.login()

    assert calls == [
        {
            "host": "custom.example.test",
            "port": 443,
            "project": "test-project",
            "api_key_value": "test-api-key",
        }
    ]


def test_login_ignores_an_empty_host(monkeypatch):
    calls = []
    monkeypatch.setenv("HOPSWORKS_API_KEY", "test-api-key")
    monkeypatch.setenv("HOPSWORKS_PROJECT", "test-project")
    monkeypatch.setenv("HOPSWORKS_HOST", "")
    monkeypatch.setattr(store.hopsworks, "login", lambda **kwargs: calls.append(kwargs))

    store.login()

    assert calls == [{"project": "test-project", "api_key_value": "test-api-key"}]
    assert "HOPSWORKS_HOST" not in store.os.environ


def test_load_features_reads_the_cache_without_logging_in(monkeypatch, tmp_path):
    path = tmp_path / "features.csv"
    path.write_text("timestamp_utc,aqi\n2026-01-01 01:00:00+00:00,2\n2026-01-01 00:00:00+00:00,1\n")
    monkeypatch.setattr(store, "login", lambda: pytest.fail("cache should be used"))

    frame = store.load_features(path=path)

    assert frame["aqi"].tolist() == [1, 2]
    assert str(frame["timestamp_utc"].dt.tz) == "UTC"

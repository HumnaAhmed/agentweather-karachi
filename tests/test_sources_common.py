import requests

from agentweather.sources import _common


def test_http_request_retries_timeout_once(monkeypatch):
    calls = []

    class Response:
        status_code = 200
        ok = True

        @staticmethod
        def json():
            return {"status": "ok"}

    def fake_get(*args, **kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            raise requests.Timeout()
        return Response()

    monkeypatch.setattr(_common.requests, "get", fake_get)
    monkeypatch.setattr(_common.time, "sleep", lambda delay: None)

    result = _common.get_json("test", "https://example.invalid", {})

    assert result == {"status": "ok"}
    assert len(calls) == 2
    assert calls[0]["timeout"] == (3, 10)


def test_http_client_returns_none_for_api_error(monkeypatch):
    calls = []

    class Response:
        status_code = 401
        ok = False

    def fake_get(*args, **kwargs):
        calls.append(kwargs)
        return Response()

    monkeypatch.setattr(_common.requests, "get", fake_get)

    result = _common.get_json("test", "https://example.invalid", {})

    assert result is None
    assert len(calls) == 1

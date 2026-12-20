import csv

import pytest
import requests

from agentweather.llm import client
from agentweather.llm.records import MAX_TEXT, CsvSink, ListSink, clean_text, new_event_id


SECRET = "gsk_test_secret_value_123"


def provider(model, result):
    def call(prompt):
        if isinstance(result, Exception):
            raise result
        return result

    return client.Provider("fake", model, call)


def run(*providers, **options):
    sink = ListSink()
    waits = []
    out = client.generate(
        "Describe 30 C.", "reporter", "report", "Template: 30 C.",
        providers=providers, sinks=(sink,), sleep=waits.append, **options,
    )
    return out, sink.records, waits


def test_the_first_answer_is_used():
    out, records, waits = run(provider("a", "Warm."), provider("b", "unused"))
    assert (out.text, out.model, out.fallback_level) == ("Warm.", "a", 0)
    assert [r.status for r in records] == ["success"]
    assert waits == []


def test_first_fails_and_second_succeeds():
    out, records, waits = run(
        provider("a", client.ProviderError("HTTPError", 500)), provider("b", "Warm.")
    )
    assert (out.model, out.fallback_level) == ("b", 1)
    assert [(r.status, r.error, r.http_status, r.fallback_level) for r in records] == [
        ("failed", "HTTPError", 500, 0), ("success", None, None, 1),
    ]
    assert waits == []


def test_all_fail_and_the_template_is_returned():
    limited = client.ProviderError("HTTPError", 429, retry_after=60)
    out, records, waits = run(provider("a", limited), provider("b", limited))
    assert (out.text, out.provider, out.fallback_level) == ("Template: 30 C.", "template", 3)
    assert records[-1].status == "fallback_template"
    assert records[-1].fallback_level == 3
    assert records[-1].response == "Template: 30 C."
    assert waits == [client.MAX_WAIT_SECONDS]


def test_no_providers_still_gives_the_template():
    out, records, _ = run()
    assert out.fallback_level == 3 and len(records) == 1


def test_timeout_goes_to_the_next_model(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", SECRET)
    timeouts = []

    def post(url, **request):
        timeouts.append(request["timeout"])
        if len(timeouts) == 1:
            raise requests.Timeout(f"timed out with {SECRET}")
        return Response(200, {"choices": [{"message": {"content": "Warm."}}]})

    monkeypatch.setattr(client.requests, "post", post)
    sink = ListSink()
    out = client.generate("p", "a", "b", "t", sinks=(sink,), sleep=lambda s: None)
    assert (out.text, out.model, out.fallback_level) == ("Warm.", client.MODEL_B, 1)
    assert timeouts == [20.0, 20.0]
    assert sink.records[0].error == "Timeout"


class Response:
    def __init__(self, status, body=None, headers=None):
        self.status_code = status
        self.body = body
        self.headers = headers or {}

    def json(self):
        return self.body


@pytest.mark.parametrize(
    "response, error",
    [
        (Response(429, headers={"retry-after": "2"}), "HTTPError"),
        (Response(200, {"choices": []}), "BadResponse"),
        (Response(200, {"choices": [{"message": {"content": None}}]}), "EmptyResponse"),
        (
            Response(200, {"choices": [{"message": {"content": "cut"}, "finish_reason": "length"}]}),
            "TruncatedResponse",
        ),
    ],
)
def test_bad_replies_are_failures(monkeypatch, response, error):
    monkeypatch.setenv("GROQ_API_KEY", SECRET)
    with pytest.raises(client.ProviderError) as caught:
        client.groq_completion("m", "p", post=lambda url, **request: response)
    assert caught.value.error == error
    assert SECRET not in str(caught.value)


def test_a_missing_key_ends_in_the_template(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    sink = ListSink()
    out = client.generate("p", "a", "b", "t", sinks=(sink,))
    assert out.text == "t"
    assert [r.error for r in sink.records] == ["MissingApiKey", "MissingApiKey", None]


def test_a_secret_never_reaches_a_record(monkeypatch, tmp_path, caplog):
    monkeypatch.setenv("GROQ_API_KEY", SECRET)
    sink, path = ListSink(), tmp_path / "logs" / "calls.csv"
    client.generate(
        f"prompt {SECRET}", "a", "b", "t",
        providers=(
            provider("a", RuntimeError(f"bad key {SECRET}")),
            provider("b", f"echo {SECRET}"),
        ),
        sinks=(sink, CsvSink(path)),
    )
    assert SECRET not in repr(sink.records)
    assert SECRET not in path.read_text(encoding="utf-8")
    assert SECRET not in caplog.text


def test_a_failing_sink_does_not_stop_the_call():
    class Broken:
        def write(self, record):
            raise OSError("disk full")

    sink = ListSink()
    out = client.generate("p", "a", "b", "t", providers=(provider("a", "ok"),),
                          sinks=(Broken(), sink))
    assert out.text == "ok" and len(sink.records) == 1


def test_csv_sink_keeps_one_header(tmp_path):
    path = tmp_path / "calls.csv"
    for _ in range(2):
        client.generate("p", "a", "b", "t", providers=(), sinks=(CsvSink(path),))
    with path.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert [row["status"] for row in rows] == ["fallback_template"] * 2


def test_text_is_truncated_and_ids_stay_exact():
    assert len(clean_text("x" * (MAX_TEXT + 10))) == MAX_TEXT
    event_id = new_event_id()
    assert int(float(event_id)) == event_id

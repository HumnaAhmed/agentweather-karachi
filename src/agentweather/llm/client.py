"""generate(): Groq model A, then Groq model B, then the caller's template text.

It never raises: the last step is the text the caller built from the numbers.
docs/llm_fallback.md says where the model names and limits come from.
"""

import logging
import os
import time
from collections.abc import Callable
from dataclasses import dataclass

import requests

from agentweather.llm.records import CallRecord, CsvSink, clean_text, new_event_id


logger = logging.getLogger(__name__)

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
MODEL_A = "openai/gpt-oss-120b"
MODEL_B = "openai/gpt-oss-20b"
TIMEOUT_SECONDS = 20.0
# Reasoning tokens count toward this limit as well as the answer.
MAX_COMPLETION_TOKENS = 1024
# One wait at most, after a 429, and never longer than this.
MAX_WAIT_SECONDS = 5.0
DEFAULT_WAIT_SECONDS = 2.0
# Level 2 is left for a third provider; none qualified (see the docs).
TEMPLATE_LEVEL = 3
TEMPLATE = "template"


class ProviderError(Exception):
    """A failed attempt, described without any server or request text."""

    def __init__(self, error: str, status: int | None = None, retry_after: float | None = None):
        super().__init__(error)
        self.error = error
        self.status = status
        self.retry_after = retry_after


@dataclass(frozen=True)
class Provider:
    name: str
    model: str
    call: Callable[[str], str]


@dataclass(frozen=True)
class Generation:
    text: str
    provider: str
    model: str
    fallback_level: int


def _seconds(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def groq_completion(model: str, prompt: str, post=None) -> str:
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        raise ProviderError("MissingApiKey")
    post = post or requests.post
    try:
        response = post(
            GROQ_URL,
            headers={"Authorization": f"Bearer {key}"},
            json={
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "max_completion_tokens": MAX_COMPLETION_TOKENS,
                "reasoning_effort": "low",
            },
            timeout=TIMEOUT_SECONDS,
        )
    except requests.RequestException as error:
        # "from None" keeps the request, and so the key, out of the traceback chain.
        raise ProviderError(type(error).__name__) from None
    if response.status_code != 200:
        raise ProviderError(
            "HTTPError", response.status_code, _seconds(response.headers.get("retry-after"))
        )
    try:
        choice = response.json()["choices"][0]
        text = (choice["message"]["content"] or "").strip()
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        raise ProviderError("BadResponse", 200) from None
    if not text:
        raise ProviderError("EmptyResponse", 200)
    if choice.get("finish_reason") == "length":
        raise ProviderError("TruncatedResponse", 200)
    return text


def groq_providers() -> tuple[Provider, ...]:
    return tuple(
        Provider("groq", model, lambda prompt, model=model: groq_completion(model, prompt))
        for model in (MODEL_A, MODEL_B)
    )


def _write(sinks, record: CallRecord) -> None:
    for sink in sinks:
        try:
            sink.write(record)
        except Exception as error:
            logger.warning("Call log write failed (%s).", type(error).__name__)


def generate(
    prompt: str,
    agent_name: str,
    purpose: str,
    fallback_text: str,
    *,
    providers: tuple[Provider, ...] | None = None,
    sinks: tuple | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> Generation:
    """Text from the first provider that answers, otherwise fallback_text."""
    providers = groq_providers() if providers is None else providers
    sinks = (CsvSink(),) if sinks is None else sinks

    def record(provider, model, level, status, started, response="", error=None, code=None):
        _write(sinks, CallRecord(
            event_id=new_event_id(),
            created_at=int(time.time()),
            agent=agent_name,
            purpose=purpose,
            provider=provider,
            model=model,
            prompt=clean_text(prompt),
            response=clean_text(response),
            latency_ms=int((time.perf_counter() - started) * 1000),
            status=status,
            error=error,
            http_status=code,
            fallback_level=level,
        ))

    waited = False
    for level, provider in enumerate(providers):
        started = time.perf_counter()
        try:
            text = provider.call(prompt)
            if not isinstance(text, str) or not text.strip():
                raise ProviderError("EmptyResponse")
        except Exception as failure:
            known = isinstance(failure, ProviderError)
            error = failure.error if known else type(failure).__name__
            code = failure.status if known else None
            record(provider.name, provider.model, level, "failed", started,
                   error=error, code=code)
            logger.warning("%s %s failed: %s %s", provider.name, provider.model, error, code or "")
            if code == 429 and not waited and level + 1 < len(providers):
                asked = failure.retry_after
                sleep(min(DEFAULT_WAIT_SECONDS if asked is None else max(asked, 0), MAX_WAIT_SECONDS))
                waited = True
            continue
        record(provider.name, provider.model, level, "success", started, response=text)
        return Generation(text, provider.name, provider.model, level)

    record(TEMPLATE, TEMPLATE, TEMPLATE_LEVEL, "fallback_template", time.perf_counter(),
           response=fallback_text)
    return Generation(fallback_text, TEMPLATE, TEMPLATE, TEMPLATE_LEVEL)

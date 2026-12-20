"""One record per attempt, and the places a record can be written to."""

import csv
import logging
import os
import secrets
import time
from dataclasses import asdict, dataclass, fields
from pathlib import Path


logger = logging.getLogger(__name__)

# Longest prompt or response kept in a record, in characters.
MAX_TEXT = 4000
CALL_LOG = Path(__file__).resolve().parents[3] / "logs" / "agent_call_log.csv"
_SECRET_NAMES = ("KEY", "TOKEN", "SECRET", "PASSWORD")


@dataclass(frozen=True)
class CallRecord:
    event_id: int
    created_at: int  # UTC epoch seconds
    agent: str
    purpose: str
    provider: str
    model: str
    prompt: str
    response: str
    latency_ms: int
    status: str  # success, failed or fallback_template
    error: str | None
    http_status: int | None
    fallback_level: int


RECORD_FIELDS = tuple(field.name for field in fields(CallRecord))


def new_event_id() -> int:
    """Milliseconds and three random digits; stays exact as a float (below 2**53)."""
    return time.time_ns() // 1_000_000 * 1000 + secrets.randbelow(1000)


def clean_text(text: object) -> str:
    """Remove the values of secret environment variables, then truncate."""
    result = str(text)
    for name, value in os.environ.items():
        if len(value) >= 8 and any(word in name.upper() for word in _SECRET_NAMES):
            result = result.replace(value, "[removed]")
    return result[:MAX_TEXT]


class ListSink:
    def __init__(self):
        self.records: list[CallRecord] = []

    def write(self, record: CallRecord) -> None:
        self.records.append(record)


class CsvSink:
    def __init__(self, path: Path = CALL_LOG):
        self.path = Path(path)

    def write(self, record: CallRecord) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        new = not self.path.exists()
        with self.path.open("a", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=RECORD_FIELDS)
            if new:
                writer.writeheader()
            writer.writerow(asdict(record))

"""Log rows are kept in memory and written once per table at the end of a run.

Every Feature Store write waits for a materialization job that takes minutes,
so writing row by row would make a run last hours.
"""

import logging
import time
from dataclasses import asdict

from agentweather import logstore
from agentweather.llm.records import CallRecord, new_event_id


logger = logging.getLogger(__name__)


class LogBuffer:
    def __init__(self):
        self.rows: dict[str, list[dict]] = {name: [] for name in logstore.TABLES}
        # One entry per table written: (rows, written, seconds).
        self.writes: dict[str, tuple[int, bool, float]] = {}

    def add(self, table: str, rows: list[dict]) -> None:
        # event_id has only three random digits, so rows made in the same
        # millisecond could share one, and the Feature Store would keep just one.
        if logstore.TABLES[table].key == "event_id":
            taken = {row["event_id"] for row in self.rows[table]}
            for row in rows:
                while row["event_id"] in taken:
                    row["event_id"] += 1
                taken.add(row["event_id"])
        self.rows[table].extend(rows)

    def write(self, record: CallRecord) -> None:
        """The call-record sink for llm.client.generate."""
        row = asdict(record)
        self.add("agent_call_log", [row])
        if row["status"] != "success":
            self.add("agent_failure_log", [row])

    def add_failure(self, agent: str, purpose: str, error: str, level: int = 0,
                    provider: str = "", model: str = "", response: str = "") -> None:
        self.add("agent_failure_log", [asdict(CallRecord(
            event_id=new_event_id(), created_at=int(time.time()), agent=agent,
            purpose=purpose, provider=provider, model=model, prompt="", response=response,
            latency_ms=0, status="failed", error=error, http_status=None,
            fallback_level=level,
        ))])

    def counts(self) -> dict[str, int]:
        return {name: len(rows) for name, rows in self.rows.items() if rows}

    def flush(self, write=logstore.write_rows) -> dict[str, tuple[int, bool, float]]:
        """One write per table that has rows. Never raises; failed rows go to logs/."""
        for name, rows in self.rows.items():
            if not rows:
                continue
            started = time.perf_counter()
            try:
                written = bool(write(name, rows))
            except Exception as error:
                logger.warning("Writing %s failed (%s).", name, type(error).__name__)
                written = False
                try:
                    logstore._keep_locally(name, rows)
                except Exception:
                    pass
            self.writes[name] = (len(rows), written, time.perf_counter() - started)
            self.rows[name] = []
        return self.writes

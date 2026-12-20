"""Create the six log groups, write one marked test row to each and read it back.

The test row has key 1 and is dated 1 January 2000. Writing it again replaces it.
"""

import argparse
import logging

from agentweather import logstore


TEST_KEY = 1
TEST_TIME = 946684800  # 2000-01-01 00:00 UTC, outside any "today" or "current" view
MARK = "TEST ROW, not real data"


def test_row(name: str) -> dict:
    table = logstore.TABLES[name]
    values = {"bigint": 0, "double": 0.0, "string": MARK, "boolean": False}
    row = {column: values[kind] for column, kind in table.columns.items()}
    row |= {table.key: TEST_KEY, "created_at": TEST_TIME, table.order_by: TEST_TIME}
    if "metric" in row:
        row["metric"] = "test_row"
    return row


def job_states(group) -> str:
    with logstore._quiet():
        executions = group.materialization_job.get_executions()
    return ", ".join(f"{e.id}: {e.state}/{e.final_status}" for e in executions) or "none"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tables", nargs="*", default=list(logstore.TABLES))
    parser.add_argument("--read-only", action="store_true", help="only read back and report")
    arguments = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    for name in arguments.tables:
        try:
            group = logstore.open_group(name)
            written = True
            if not arguments.read_only:
                written = logstore.write_rows(name, [test_row(name)], group=group)
            with logstore._quiet():
                frame = group.read(dataframe_type="pandas")
            key = logstore.TABLES[name].key
            print(f"RESULT {name}: written={written} rows={len(frame)} "
                  f"keys={sorted(frame[key].tolist())} jobs=[{job_states(group)}]", flush=True)
        except Exception as error:
            print(f"RESULT {name}: failed ({type(error).__name__})", flush=True)


if __name__ == "__main__":
    main()

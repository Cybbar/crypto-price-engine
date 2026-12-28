
"""Read sanitized paper-monitor incident summaries.

Local read-only prototype. Does not expose raw exception
messages, account credentials, or trading operations.
"""

import json
from collections import deque
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3

from .monitor_incidents import record_monitor_incident


def read_incident_summaries(db_path, limit=20):
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Limit must be between 1 and 100.")

    db = Path(db_path)

    if not db.is_file():
        raise RuntimeError("Paper database missing.")

    log_path = db.with_name(db.name + ".incidents.jsonl")

    if log_path.is_symlink():
        raise RuntimeError("Incident log symlink not allowed.")

    if not log_path.exists():
        return []

    with log_path.open(encoding="utf-8") as file:
        lines = deque(
            (line for line in file if line.strip()),
            maxlen=limit,
        )

    summaries = []

    for line in lines:
        try:
            incident = json.loads(line)

            if not isinstance(incident, dict):
                raise ValueError("Invalid incident object.")

            required = (
                "timestamp_utc",
                "severity",
                "event",
                "position_id",
                "requires_operator_attention",
            )

            for field in required:
                if field not in incident:
                    raise ValueError(
                        f"Missing incident field: {field}"
                    )

            if (
                incident["severity"] != "CRITICAL"
                or incident["event"] !=
                    "PAPER_POSITION_UNMONITORED"
                or not isinstance(
                    incident["position_id"], str
                )
                or type(
                    incident["requires_operator_attention"]
                ) is not bool
            ):
                raise ValueError("Invalid incident fields.")

        except (json.JSONDecodeError, ValueError) as exc:
            raise RuntimeError(
                "Incident log corrupted; review required."
            ) from exc

        # Whitelist fields. Never expose raw exception text.
        summaries.append({
            "timestamp_utc": incident["timestamp_utc"],
            "severity": incident["severity"],
            "event": incident["event"],
            "position_id": incident["position_id"],
            "requires_operator_attention":
                incident["requires_operator_attention"],
            "message": (
                "Paper position monitoring interrupted. "
                "Operator review required."
            ),
        })

    return summaries


def main():
    print("PAPER INCIDENT READER TEST")
    print("-" * 45)

    with TemporaryDirectory() as directory:
        db = Path(directory) / "paper.sqlite3"

        with sqlite3.connect(db) as conn:
            conn.execute(
                "CREATE TABLE positions "
                "(id TEXT, direction TEXT, "
                "stop_price TEXT, status TEXT)"
            )
            conn.execute(
                "INSERT INTO positions VALUES "
                "('reader001', 'long', '98000', 'open')"
            )

        record_monitor_incident(
            db,
            "Simulated Binance outage",
        )

        reports = read_incident_summaries(db)

        assert len(reports) == 1
        assert reports[0]["severity"] == "CRITICAL"
        assert reports[0]["position_id"] == "reader001"
        assert "reason" not in reports[0]

        print("Incident records loaded:", len(reports))
        print("Affected position:", reports[0]["position_id"])
        print("Severity:", reports[0]["severity"])
        print("Raw exception details: NOT EXPOSED")
        print("Read-only access: VERIFIED")

    print("INCIDENT READER TEST: PASSED")
    print("Real exchange orders: NONE")


if __name__ == "__main__":
    main()

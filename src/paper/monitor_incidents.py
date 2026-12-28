
"""Record critical paper-monitor incidents for operator review."""

import json
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory


def record_monitor_incident(db_path, reason):
    """Record a failure if a paper position remains open."""

    db = Path(db_path)

    if not db.is_file():
        raise RuntimeError("Paper database missing.")

    with sqlite3.connect(
        db.resolve().as_uri() + "?mode=ro",
        uri=True,
    ) as conn:
        positions = conn.execute(
            "SELECT id, direction, stop_price "
            "FROM positions WHERE status='open'"
        ).fetchall()

    if not positions:
        return None

    if len(positions) != 1:
        raise RuntimeError(
            "Unexpected open-position count; manual review required."
        )

    position_id, direction, stop_price = positions[0]

    incident = {
        "timestamp_utc": datetime.now(
            timezone.utc
        ).isoformat(),
        "severity": "CRITICAL",
        "event": "PAPER_POSITION_UNMONITORED",
        "reason": str(reason),
        "position_id": position_id,
        "direction": direction,
        "stop_price": stop_price,
        "new_entries_allowed": False,
        "requires_operator_attention": True,
    }

    log_path = db.with_name(
        db.name + ".incidents.jsonl"
    )

    # Append an incident independently of the account database.
    fd = os.open(
        log_path,
        os.O_WRONLY | os.O_CREAT | os.O_APPEND,
        0o600,
    )

    with os.fdopen(fd, "a", encoding="utf-8") as file:
        file.write(json.dumps(incident) + "\n")
        file.flush()
        os.fsync(file.fileno())

    print(
        "CRITICAL ALERT: OPEN PAPER POSITION "
        "IS NOT BEING MONITORED!",
        file=sys.stderr,
        flush=True,
    )
    print(
        f"Position: {position_id} | Reason: {reason}",
        file=sys.stderr,
        flush=True,
    )

    return incident


def main():
    print("MONITOR INCIDENT LOGGING TEST")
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
                "('alert001', 'long', '98000', 'open')"
            )

        incident = record_monitor_incident(
            db,
            "Simulated Binance outage",
        )

        assert incident is not None
        assert incident["severity"] == "CRITICAL"
        assert incident["position_id"] == "alert001"

        log_path = db.with_name(
            db.name + ".incidents.jsonl"
        )

        assert log_path.is_file()

        with log_path.open(encoding="utf-8") as file:
            saved = json.loads(file.readline())

        assert saved == incident

        print("Critical incident: RECORDED")
        print("Open position: IDENTIFIED")
        print("Incident file: CREATED")
        print("Saved incident: VERIFIED")

    print("MONITOR INCIDENT TEST: PASSED")
    print("Real exchange orders: NONE")


if __name__ == "__main__":
    main()

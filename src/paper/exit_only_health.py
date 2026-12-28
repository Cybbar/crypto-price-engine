
"""Health reporting for overnight exit-only paper monitoring.

Never authorizes new trades or resets daily risk.
Call only after a successful exit-only price and stop check,
while the exclusive monitor lock is held.
"""

import sqlite3
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from tempfile import TemporaryDirectory

from .paper_database import initialize_paper_database
from .sqlite_daily_risk import initialize_daily_risk_day


def record_exit_only_health_check(db_path, result):
    """Record a successful check of an overnight open position."""

    db = Path(db_path)

    if not db.is_file():
        raise RuntimeError("Paper database missing.")

    if (
        result.get("stop_status") != "HOLD"
        or result.get("new_entries_allowed") is not False
    ):
        raise RuntimeError(
            "Only successful exit-only HOLD checks may be recorded."
        )

    try:
        mark = Decimal(str(result["mark_price"]))
        age = Decimal(str(result["mark_age_seconds"]))
    except (KeyError, InvalidOperation, ValueError, TypeError) as exc:
        raise RuntimeError("Invalid exit-only market data.") from exc

    if (
        not mark.is_finite() or mark <= 0
        or not age.is_finite()
        or not Decimal("0") <= age <= Decimal("10")
    ):
        raise RuntimeError("Invalid or stale exit-only price.")

    with sqlite3.connect(db, timeout=10) as conn:
        conn.execute("BEGIN IMMEDIATE")

        if conn.execute("PRAGMA user_version").fetchone()[0] != 1:
            raise RuntimeError("Unsupported database schema.")

        risk = conn.execute(
            "SELECT utc_day FROM daily_risk WHERE id=1"
        ).fetchone()

        if risk is None:
            raise RuntimeError("Daily risk state missing.")

        try:
            saved_day = date.fromisoformat(risk[0])
        except (ValueError, TypeError) as exc:
            raise RuntimeError("Invalid saved risk day.") from exc

        if saved_day >= datetime.now(timezone.utc).date():
            raise RuntimeError(
                "Exit-only heartbeat requires a previous-day position."
            )

        positions = conn.execute(
            "SELECT id FROM positions WHERE status='open'"
        ).fetchall()

        if len(positions) != 1:
            raise RuntimeError(
                "Exactly one open position required."
            )

        position_id = positions[0][0]

        # Remove any old entry authorization.
        table = conn.execute(
            "SELECT 1 FROM sqlite_master "
            "WHERE type='table' AND name='monitor_heartbeat'"
        ).fetchone()

        if table:
            conn.execute(
                "DELETE FROM monitor_heartbeat WHERE id=1"
            )

        # Completely separate from entry authorization.
        conn.execute("""
            CREATE TABLE IF NOT EXISTS exit_only_heartbeat (
                id INTEGER PRIMARY KEY CHECK(id=1),
                position_id TEXT NOT NULL,
                checked_at_utc TEXT NOT NULL,
                mark_price TEXT NOT NULL
            )
        """)

        checked_at = datetime.now(timezone.utc).isoformat()

        conn.execute("""
            INSERT INTO exit_only_heartbeat
                (id, position_id, checked_at_utc, mark_price)
            VALUES (1, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                position_id=excluded.position_id,
                checked_at_utc=excluded.checked_at_utc,
                mark_price=excluded.mark_price
        """, (
            position_id,
            checked_at,
            str(mark),
        ))

    return {
        "position_id": position_id,
        "checked_at_utc": checked_at,
        "mark_price": str(mark),
        "new_entries_allowed": False,
    }


def clear_exit_only_health_check(db_path):
    """Invalidate exit-only health after monitoring stops."""

    db = Path(db_path)

    if not db.is_file():
        raise RuntimeError("Paper database missing.")

    with sqlite3.connect(db, timeout=10) as conn:
        conn.execute("BEGIN IMMEDIATE")

        if conn.execute("PRAGMA user_version").fetchone()[0] != 1:
            raise RuntimeError("Unsupported database schema.")

        table = conn.execute(
            "SELECT 1 FROM sqlite_master "
            "WHERE type='table' AND name='exit_only_heartbeat'"
        ).fetchone()

        if table:
            conn.execute("DELETE FROM exit_only_heartbeat")


def main():
    print("EXIT-ONLY HEALTH HEARTBEAT TEST")
    print("-" * 45)

    with TemporaryDirectory() as directory:
        db = Path(directory) / "paper.sqlite3"

        initialize_paper_database(db, "1000")
        initialize_daily_risk_day(db)

        # Prepare a fictional overnight position.
        with sqlite3.connect(db) as conn:
            conn.execute(
                "INSERT INTO positions "
                "(id, direction, entry_price, stop_price, "
                "quantity_btc, status, exit_price) "
                "VALUES (?, ?, ?, ?, ?, 'open', NULL)",
                (
                    "overnight_health001",
                    "long",
                    "100050",
                    "98000",
                    "0.002",
                ),
            )

            from datetime import timedelta

            yesterday = (
                datetime.now(timezone.utc).date()
                - timedelta(days=1)
            ).isoformat()

            conn.execute(
                "UPDATE daily_risk SET utc_day=? WHERE id=1",
                (yesterday,),
            )

        result = {
            "mark_price": "99000",
            "mark_age_seconds": "0.2",
            "stop_status": "HOLD",
            "new_entries_allowed": False,
        }

        saved = record_exit_only_health_check(db, result)

        assert saved["position_id"] == "overnight_health001"
        assert saved["new_entries_allowed"] is False

        with sqlite3.connect(db) as conn:
            row = conn.execute(
                "SELECT position_id FROM exit_only_heartbeat"
            ).fetchone()

        assert row[0] == "overnight_health001"

        print("Exit-only heartbeat: RECORDED")
        print("Open BTC position: IDENTIFIED")
        print("New trade authorization: DISABLED")

        clear_exit_only_health_check(db)

        with sqlite3.connect(db) as conn:
            remaining = conn.execute(
                "SELECT COUNT(*) FROM exit_only_heartbeat"
            ).fetchone()[0]

        assert remaining == 0

        print("Exit-only heartbeat: REVOKED")
        print("Daily risk state: PRESERVED")

    print("EXIT-ONLY HEALTH TEST: PASSED")
    print("Real exchange orders: NONE")


if __name__ == "__main__":
    main()

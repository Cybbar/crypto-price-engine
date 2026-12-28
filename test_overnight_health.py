
import sqlite3
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from src.paper.paper_database import initialize_paper_database
from src.paper.sqlite_daily_risk import initialize_daily_risk_day
from src.paper.sqlite_monitor_heartbeat import record_verified_equity_check
from src.paper.atomic_trade_open import open_paper_position
from src.paper.safe_monitor_runner import start_safe_monitor
from src.paper.monitor_liveness import monitor_is_running
from src.paper.paper_startup import inspect_paper_startup

print("OVERNIGHT HEALTH INTEGRATION TEST")
print("-" * 45)

with TemporaryDirectory() as directory:
    db = Path(directory) / "paper.sqlite3"

    initialize_paper_database(db, "1000")
    initialize_daily_risk_day(db)

    with patch(
        "src.paper.live_equity_check.fetch_validated_mark_price",
        return_value=(Decimal("100000"), 0.2),
    ):
        record_verified_equity_check(db)

    with patch(
        "src.paper.atomic_trade_open.monitor_is_running",
        return_value=True,
    ):
        open_paper_position(
            db, "health_integration001", "long",
            "100000", "98000", "0.002",
        )

    yesterday = (
        datetime.now(timezone.utc).date()
        - timedelta(days=1)
    ).isoformat()

    with sqlite3.connect(db) as conn:
        conn.execute(
            "UPDATE daily_risk SET utc_day=? WHERE id=1",
            (yesterday,),
        )

    print("Overnight position: CREATED")

    observed = []

    def inspect_during_monitor(seconds):
        # This runs between the HOLD and SETTLED checks.
        with sqlite3.connect(db) as conn:
            row = conn.execute(
                "SELECT position_id, checked_at_utc, mark_price "
                "FROM exit_only_heartbeat WHERE id=1"
            ).fetchone()

            entry_count = conn.execute(
                "SELECT COUNT(*) FROM monitor_heartbeat"
            ).fetchone()[0]

        assert row is not None
        assert row[0] == "health_integration001"
        assert Decimal(row[2]) == Decimal("99000")
        assert entry_count == 0
        assert monitor_is_running(db)

        checked = datetime.fromisoformat(row[1])
        age = (
            datetime.now(timezone.utc) - checked
        ).total_seconds()

        assert 0 <= age <= 15

        observed.append(True)

        print("Exit-only heartbeat during HOLD: VERIFIED")
        print("Heartbeat position:", row[0])
        print("Entry authorization: DISABLED")

    with (
        patch(
            "src.paper.exit_only_recovery.fetch_validated_mark_price",
            side_effect=[
                (Decimal("99000"), 0.2),
                (Decimal("90000"), 0.2),
            ],
        ),
        patch(
            "src.paper.safe_monitor_runner.time.sleep",
            side_effect=inspect_during_monitor,
        ),
    ):
        completed = start_safe_monitor(
            db,
            cycles=2,
            interval_seconds=0,
        )

    assert completed == 2
    assert len(observed) == 1

    with sqlite3.connect(db) as conn:
        position_status = conn.execute(
            "SELECT status FROM positions "
            "WHERE id='health_integration001'"
        ).fetchone()[0]

        exit_health_count = conn.execute(
            "SELECT COUNT(*) FROM exit_only_heartbeat"
        ).fetchone()[0]

        entry_heartbeat_count = conn.execute(
            "SELECT COUNT(*) FROM monitor_heartbeat"
        ).fetchone()[0]

        transaction_count = conn.execute(
            "SELECT COUNT(*) FROM transactions"
        ).fetchone()[0]

        balance = conn.execute(
            "SELECT balance FROM account WHERE id=1"
        ).fetchone()[0]

    assert position_status == "closed"
    assert exit_health_count == 0
    assert entry_heartbeat_count == 0
    assert transaction_count == 3
    assert not monitor_is_running(db)

    state = inspect_paper_startup(db)
    assert state["status"] == "ROLLOVER_REQUIRED"
    assert state["saved_day"] == yesterday

    print()
    print("Recovered position: CLOSED")
    print("Exit-only heartbeat after settlement: CLEARED")
    print("Entry heartbeat: REVOKED")
    print("Monitor lock: RELEASED")
    print("Previous risk date: PRESERVED")
    print("Final balance:", balance, "USDT")

print()
print("OVERNIGHT HEALTH INTEGRATION TEST: PASSED")
print("Real exchange orders: NONE")

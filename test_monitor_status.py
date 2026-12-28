import sqlite3
import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from src.api import app
from src.paper.atomic_trade_open import open_paper_position
from src.paper.exit_only_health import record_exit_only_health_check
from src.paper.monitor_lock import exclusive_monitor_lock
from src.paper.paper_database import initialize_paper_database
from src.paper.sqlite_daily_risk import initialize_daily_risk_day
from src.paper.sqlite_monitor_heartbeat import record_verified_equity_check


class MonitorStatusTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.db = Path(directory) / "paper.sqlite3"
        self.enterContext(patch.object(app, "PAPER_DB", self.db))
        initialize_paper_database(self.db, "1000")
        initialize_daily_risk_day(self.db)
        with exclusive_monitor_lock(self.db), patch(
            "src.paper.live_equity_check.fetch_validated_mark_price",
            return_value=(Decimal("100000"), 0.2),
        ):
            record_verified_equity_check(self.db)
            open_paper_position(
                self.db, "position1", "long", "100000", "98000", "0.002"
            )

    def set_risk_day(self, days):
        day = datetime.now(timezone.utc).date() + timedelta(days=days)
        with sqlite3.connect(self.db) as conn:
            conn.execute("UPDATE daily_risk SET utc_day=?", (day.isoformat(),))

    def record_overnight_check(self):
        self.set_risk_day(-1)
        record_exit_only_health_check(self.db, {
            "stop_status": "HOLD",
            "new_entries_allowed": False,
            "mark_price": "99000",
            "mark_age_seconds": 0.2,
        })

    def assert_unverified(self):
        status = app.get_monitor_status()
        self.assertEqual(status["monitor_state"], "EXIT_ONLY_UNVERIFIED")
        self.assertFalse(status["exit_only_heartbeat_recent"])
        self.assertTrue(status["requires_attention"])

    def test_normal_heartbeat_cannot_verify_overnight_monitor(self):
        with exclusive_monitor_lock(self.db):
            status = app.get_monitor_status()
            self.assertEqual(status["monitor_state"], "HEARTBEAT_RECENT")
            self.assertTrue(status["heartbeat_recent"])
            self.assertFalse(status["requires_attention"])
            self.set_risk_day(-1)
            self.assert_unverified()

    def test_fresh_exit_check_requires_lock_and_never_grants_entry(self):
        with exclusive_monitor_lock(self.db):
            self.record_overnight_check()
            status = app.get_monitor_status()
            self.assertEqual(status["monitor_state"], "EXIT_ONLY_VERIFIED")
            self.assertFalse(status["requires_attention"])
            self.assertTrue(status["exit_only_heartbeat_recent"])
            self.assertLessEqual(status["exit_only_heartbeat_age_seconds"], 15)
            self.assertFalse(status["heartbeat_recent"])
            self.assertFalse(status["risk_day_current"])
            with sqlite3.connect(self.db) as conn:
                entry = conn.execute("SELECT * FROM monitor_heartbeat").fetchone()
                self.assertIsNone(entry)

        status = app.get_monitor_status()
        self.assertEqual(status["monitor_state"], "OFFLINE")
        self.assertTrue(status["requires_attention"])

    def test_invalid_exit_checks_need_attention(self):
        with exclusive_monitor_lock(self.db):
            self.record_overnight_check()
            now = datetime.now(timezone.utc)
            for position, checked in [
                ("other", now.isoformat()),
                ("position1", (now - timedelta(seconds=20)).isoformat()),
                ("position1", (now + timedelta(minutes=5)).isoformat()),
                ("position1", now.replace(tzinfo=None).isoformat()),
                ("position1", "invalid"),
            ]:
                with self.subTest(position=position, checked=checked):
                    with sqlite3.connect(self.db) as conn:
                        conn.execute(
                            "UPDATE exit_only_heartbeat SET position_id=?, checked_at_utc=?",
                            (position, checked),
                        )
                    self.assert_unverified()

    def test_exit_check_requires_previous_risk_day(self):
        with exclusive_monitor_lock(self.db):
            self.record_overnight_check()
            self.set_risk_day(1)
            self.assert_unverified()
            self.set_risk_day(0)
            status = app.get_monitor_status()
            self.assertEqual(status["monitor_state"], "HEARTBEAT_STALE_OR_MISSING")
            self.assertTrue(status["requires_attention"])

    def test_cleared_exit_check_and_closed_position(self):
        with exclusive_monitor_lock(self.db):
            self.record_overnight_check()
            with sqlite3.connect(self.db) as conn:
                conn.execute("DELETE FROM exit_only_heartbeat")
            self.assert_unverified()

            # A settlement can become visible before heartbeat cleanup.
            self.record_overnight_check()
            with sqlite3.connect(self.db) as conn:
                conn.execute("UPDATE positions SET status='closed'")
            status = app.get_monitor_status()
            self.assertFalse(status["exit_only_heartbeat_recent"])
            self.assertFalse(status["requires_attention"])
            self.assertEqual(status["open_positions"], 0)


if __name__ == "__main__":
    unittest.main()

import sqlite3
import unittest
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from src.paper.monitor_liveness import monitor_is_running
from src.paper.monitor_lock import exclusive_monitor_lock
from src.paper.paper_database import initialize_paper_database
from src.paper.persistent_market_monitor import main, run_monitor
from src.paper.sqlite_daily_risk import initialize_daily_risk_day
from src.paper.sqlite_monitor_heartbeat import record_verified_equity_check


class MonitorLockingTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.db = Path(directory) / "paper.sqlite3"
        initialize_paper_database(self.db, "1000")
        initialize_daily_risk_day(self.db)
        self.fetch = self.enterContext(patch(
            "src.paper.live_equity_check.fetch_validated_mark_price",
            return_value=(Decimal("100000"), 0.2),
        ))

    def heartbeat(self):
        with sqlite3.connect(self.db) as conn:
            return conn.execute("SELECT * FROM monitor_heartbeat").fetchone()

    def run_cli(self):
        with patch("sys.argv", ["monitor", "--db", str(self.db), "--cycles", "1"]):
            main()

    def test_duplicate_start_preserves_active_monitor_heartbeat(self):
        with exclusive_monitor_lock(self.db):
            record_verified_equity_check(self.db)
            original = self.heartbeat()
            self.assertIsNotNone(original)
            self.fetch.reset_mock()
            with self.assertRaisesRegex(RuntimeError, "already running"):
                self.run_cli()
            with self.assertRaisesRegex(RuntimeError, "already running"):
                run_monitor(self.db, cycles=1)
            self.fetch.assert_not_called()
            self.assertEqual(self.heartbeat(), original)
            self.assertTrue(monitor_is_running(self.db))

    def test_cli_holds_lock_during_check_and_releases_on_return(self):
        def fetch_while_locked():
            self.assertTrue(monitor_is_running(self.db))
            return Decimal("100000"), 0.2

        self.fetch.side_effect = fetch_while_locked
        self.run_cli()
        self.fetch.assert_called_once()
        self.assertFalse(monitor_is_running(self.db))
        self.assertIsNone(self.heartbeat())

    def test_failure_clears_heartbeat_and_allows_restart(self):
        self.fetch.side_effect = [
            (Decimal("100000"), 0.2),
            RuntimeError("Simulated outage"),
        ]
        with self.assertRaisesRegex(RuntimeError, "heartbeat revoked"):
            run_monitor(self.db, cycles=2, interval_seconds=0)
        self.assertFalse(monitor_is_running(self.db))
        self.assertIsNone(self.heartbeat())
        self.fetch.side_effect = None
        self.assertEqual(run_monitor(self.db, cycles=1), 1)


if __name__ == "__main__":
    unittest.main()

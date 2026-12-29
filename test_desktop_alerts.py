"""Exercise desktop delivery with a fake sender and a temporary status file."""

import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from src.api import dashboard
from src.desktop_alerts import Alert, check, notify, save


class DesktopAlertsTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 29, 0, 30, tzinfo=timezone.utc)
        self.paper = {"risk_day": "2026-12-29", "locked": False, "positions": []}
        self.monitor = {"monitor_state": "HEARTBEAT_RECENT", "open_positions": 0,
                        "risk_day_current": True}
        self.breakout = {"recent": []}
        self.state = {}
        self.sent = []
        self.path = Path(self.enterContext(TemporaryDirectory())) / "status.json"
        self.enterContext(patch.object(dashboard, "ALERTS_FILE", self.path))

    def poll(self, seconds=0, send=None):
        self.now += timedelta(seconds=seconds)
        check(self.state, self.now, self.monitor, self.paper, self.breakout, send or self.sent.append)
        save(self.path, self.state)
        self.state = json.loads(self.path.read_text())

    def test_new_signal_deduplicated_across_restarts_and_missing_reports(self):
        row = dict(start=self.now + timedelta(minutes=30), decision="LONG", state="PENDING")
        self.breakout["recent"] = [row]
        self.poll()
        self.poll(10)
        self.breakout = None
        self.poll(10)
        self.breakout = {"recent": [row]}
        self.poll(10)
        self.assertEqual(len(self.sent), 1)
        self.assertIn("LONG", self.sent[0].title)
        row.update(start=row["start"] + timedelta(days=1), decision="SHORT")
        self.paper["risk_day"] = "2026-12-30"
        self.poll(86400)
        self.assertEqual(len(self.sent), 2)
        self.assertIn("SHORT", self.sent[-1].title)

    def test_no_old_or_unconfirmed_signal(self):
        for direction, state, age in [("LONG", "PENDING", 25), ("SHORT", "COMPLETE", 0),
                                      ("NO_BREAKOUT", "NO_ENTRY", 0), ("UNCONFIRMED", "PENDING", 0)]:
            self.breakout["recent"] = [dict(start=self.now - timedelta(hours=age),
                                             decision=direction, state=state)]
            self.poll()
        self.assertEqual(self.sent, [])

    def test_monitor_grace_recovery_and_recurring_outage(self):
        self.monitor["monitor_state"] = "OFFLINE"
        self.poll()
        self.poll(20)
        self.assertFalse(self.sent)
        self.poll(10)
        self.poll(80)
        self.monitor["monitor_state"] = "HEARTBEAT_RECENT"
        self.poll(send=Mock(side_effect=OSError))
        self.assertTrue(self.state["failed"])
        self.poll()
        self.poll(10)
        self.monitor = None
        self.poll()
        self.poll(30)
        self.assertEqual([a.key for a in self.sent], ["monitor", "recovered", "monitor"])

    def test_exit_only_and_open_position(self):
        self.monitor.update(monitor_state="EXIT_ONLY_VERIFIED", open_positions=1, risk_day_current=False)
        self.paper.update(risk_day="2026-12-28", positions=[{}])
        self.poll()
        self.monitor["monitor_state"] = "EXIT_ONLY_UNVERIFIED"
        self.poll(1)
        self.poll(10)
        self.assertEqual(len(self.sent), 2)
        self.assertTrue(self.sent[0].key.startswith("rollover:"))
        self.assertEqual(self.sent[1].key, "unprotected")
        self.assertTrue(self.sent[1].critical)

    def test_failed_delivery_retries_and_status_expires(self):
        self.paper["locked"] = True
        self.poll(send=Mock(side_effect=OSError))
        status = dashboard.desktop_status(self.now)
        self.assertEqual(status["status"], "DELIVERY_FAILED")
        self.assertEqual(status["history"], [])
        self.poll(10)
        self.poll(20)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.sent[0].key, "lock:2026-12-29")
        status = dashboard.desktop_status(self.now)
        self.assertEqual(status["status"], "ACTIVE")
        self.assertEqual(status["history"][0]["title"], self.sent[0].title)
        self.assertEqual(dashboard.desktop_status(self.now + timedelta(seconds=46))["status"], "OFFLINE")

    @patch("src.desktop_alerts.subprocess.run")
    def test_requires_desktop_acknowledgement(self, run):
        item = Alert("test", "Test", "Body")
        run.return_value.stdout = "0"
        with self.assertRaises(OSError):
            notify(item)
        run.return_value.stdout = "17\n"
        self.assertEqual(notify(item), 17)
        self.assertEqual(run.call_args.args[0][-2:], ["Test", "Body"])

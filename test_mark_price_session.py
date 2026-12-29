"""Monitor connections are reusable, while each price must be newly checked."""
import os
import sqlite3
import unittest
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import ccxt

from src.paper.monitor_liveness import monitor_is_running
from src.paper.paper_database import initialize_paper_database
from src.paper.persistent_market_monitor import main
from src.paper.sqlite_daily_risk import initialize_daily_risk_day

from src.paper.live_equity_check import fetch_validated_mark_price, mark_price_session


class MarkPriceSessionTests(unittest.TestCase):
    @patch("src.paper.live_equity_check.ccxt.binanceusdm")
    def test_session_reuses_connection_but_validates_each_response(self, factory):
        client = factory.return_value
        now = int(datetime.now(timezone.utc).timestamp() * 1000)
        client.fapiPublicGetPremiumIndex.side_effect = [
            {"markPrice": "100", "time": now},
            {"markPrice": "101", "time": now},
            {"markPrice": "102", "time": now - 90000},
            {"markPrice": "103", "time": now},
        ]
        with self.assertRaisesRegex(RuntimeError, "stale"):
            with mark_price_session():
                self.assertEqual(fetch_validated_mark_price()[0], Decimal("100"))
                self.assertEqual(fetch_validated_mark_price()[0], Decimal("101"))
                client.close.assert_not_called()
                fetch_validated_mark_price()
        factory.assert_called_once()
        client.close.assert_called_once()
        self.assertEqual(fetch_validated_mark_price()[0], Decimal("103"))
        self.assertEqual(factory.call_count, 2)
        self.assertEqual(client.close.call_count, 2)
        self.assertEqual(client.fapiPublicGetPremiumIndex.call_count, 4)

    @patch("src.paper.live_equity_check.ccxt.binanceusdm")
    def test_only_transport_errors_return_temporary_failure_after_cleanup(self, factory):
        db = Path(self.enterContext(TemporaryDirectory())) / "paper.sqlite3"
        initialize_paper_database(db)
        initialize_daily_risk_day(db)
        self.enterContext(patch("sys.argv", [
            "monitor", "--db", str(db), "--cycles", "2", "--interval", "0"
        ]))
        feed = factory.return_value.fapiPublicGetPremiumIndex
        now = int(datetime.now(timezone.utc).timestamp() * 1000)
        for failure, expected in [
            (ccxt.NetworkError("offline"), SystemExit),
            (ccxt.RequestTimeout("timeout"), SystemExit),
            (ccxt.RateLimitExceeded("rate limited"), RuntimeError),
            ({"markPrice": "100", "time": now - 90000}, RuntimeError),
        ]:
            with self.subTest(failure=failure):
                feed.side_effect = [{"markPrice": "100", "time": now}, failure]
                with self.assertRaises(expected) as caught:
                    main()
                if expected is SystemExit:
                    self.assertEqual(caught.exception.code, os.EX_TEMPFAIL)
                self.assertFalse(monitor_is_running(db))
                with sqlite3.connect(db) as conn:
                    self.assertEqual(conn.execute("SELECT COUNT(*) FROM monitor_heartbeat").fetchone(), (0,))

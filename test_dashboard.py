"""Offline checks for read-only dashboard sources, missing data and market freshness."""

import sqlite3
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
import pandas as pd
from fastapi import HTTPException

from src.api import app, dashboard
from src.paper.paper_database import initialize_paper_database
from src.paper.sqlite_daily_risk import initialize_daily_risk_day


class DashboardTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root / "paper.sqlite3"
        self.enterContext(patch.object(dashboard, "REPORTS", self.root))

    def test_local_assets_and_missing_sources(self):
        self.assertTrue(app.overview().path.is_file())
        for filename in ("dashboard.css", "dashboard.js"):
            self.assertTrue((app.STATIC / filename).is_file())
        with patch.object(app, "PAPER_DB", self.db), patch.object(app, "FORECAST_REPORT", self.root / "missing"):
            state = app.get_dashboard_data()
            self.assertTrue(all(state[k] is None for k in ("paper", "breakout", "performance", "forecast")))
            self.assertFalse(self.db.exists())
        with patch.object(dashboard, "urlopen", side_effect=AssertionError), self.assertRaises(HTTPException) as err:
            app.get_market_data(cached=True)
        self.assertEqual(err.exception.status_code, 503)

    def test_paper_snapshot_reads_ledger_peak_without_mutation(self):
        initialize_paper_database(self.db)
        initialize_daily_risk_day(self.db)
        with sqlite3.connect(self.db) as conn:
            conn.execute("UPDATE account SET balance='1025'")
            conn.execute("INSERT INTO transactions VALUES ('1',NULL,'pnl','50'),('2',NULL,'fee','-25')")
            conn.execute("INSERT INTO positions VALUES ('1','long','100','98','1','open',NULL)")
        before = self.db.read_bytes()
        result = dashboard.paper(self.db)
        self.assertEqual(result['cash_peak'], 1050)
        self.assertEqual(result['cash'], 1025)
        self.assertEqual(result['risk_floor'], 985)
        self.assertEqual(result['positions'][0]['stop'], 98)
        self.assertEqual(before, self.db.read_bytes())

    def test_market_uses_closed_bars_for_indicators(self):
        now = datetime(2026,12,28,19,10,tzinfo=timezone.utc)
        index = pd.date_range(end=now.replace(minute=0), periods=800, freq="h")
        close = 50000 + np.sin(np.arange(len(index))/6)*500
        bars = pd.DataFrame(dict(open=close, high=close+10, low=close-10, close=close), index=index)
        first = dashboard.market_payload(bars, now, True)
        self.assertEqual(first["volume"], [None] * 721)
        bars["volume"] = np.arange(len(bars))
        bars.loc[index[-1],["high","close"]] = 90000
        last = dashboard.market_payload(bars, now, True)
        for field in ("trend","adx","regime_at","direction","volatility"):
            self.assertEqual(first[field],last[field])
        self.assertEqual(last["bars"][-1][-1],90000)
        self.assertEqual(last["volume"], list(range(79, 800)))
        self.assertEqual(len(last["bars"]),721)
        with self.assertRaises(ValueError):
            dashboard.market_payload(bars,now,False)
        with self.assertRaises(ValueError):
            dashboard.market_payload(bars.drop(index[55]),now,True)

    def test_cached_prices_on_network_failure(self):
        root = self.root / "breakout_forward"
        root.mkdir()
        index = pd.date_range("2020-01-01", periods=800, freq="h", tz="UTC")
        prices = np.arange(800)+1000
        pd.DataFrame(dict(timestamp=index,open=prices,close=prices,high=prices+1,low=prices-1)).to_csv(
            root / "history.csv", index=False)
        with patch.object(dashboard,"_cache",None), patch.object(dashboard,"_expiry",0), \
                patch.object(dashboard,"urlopen",side_effect=OSError) as request:
            self.assertEqual(app.get_market_data()["source"],"cache")
            self.assertEqual(app.get_market_data()["as_of"],index[-1]+timedelta(hours=1))
            request.assert_called_once()

    def test_breakout_first_deadline_missing_days_and_pending(self):
        root = self.root / "breakout_forward"
        root.mkdir()
        (root / "history.csv").touch()
        start = dashboard.FIRST
        self.assertEqual(dashboard.breakout(start-timedelta(minutes=1))["status"],"Scheduled")
        overdue = dashboard.breakout(start)
        self.assertEqual((overdue["status"],overdue["missed"]),("Stale",1))
        row = {"entry":start.isoformat(),"issued":(start-timedelta(minutes=30)).isoformat(),
               "decision":"LONG","state":"PENDING"}
        pd.DataFrame([row]).to_csv(root/"scores.csv",index=False)
        report = dashboard.breakout(start+timedelta(days=2))
        self.assertEqual((report["pending"],report["missed"]),(1,2))
        self.assertEqual(report["next_outcome"],start+timedelta(days=7))
        pd.DataFrame([row,row]).to_csv(root/"scores.csv",index=False)
        self.assertIsNone(dashboard.available(dashboard.breakout,start))

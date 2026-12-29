"""Offline checks of historical simulation summaries and the sizing calculator."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi import HTTPException

from src.api import app, dashboard, lab
from src.data.account_backtest import run_account
from test_account_backtest import bars, candles


class SimulationTests(unittest.TestCase):
    def test_simulated_daily_and_monthly_changes_reconcile_to_cash(self):
        frame = candles(72, "2026-01-31 00:00")
        frame.loc[0, "long_signal"] = True
        frame.loc[4, "low"] = 95000
        result = lab.describe(run_account(bars(frame), 2))
        json.dumps(result, allow_nan=False)
        self.assertEqual(len(result["trades"]), 1)
        self.assertEqual(result["profit_factor"], 0)
        self.assertLess(result["sharpe"], 0)
        self.assertEqual(len(result["curve"]), 3)
        self.assertEqual(len(result["monthly"]), 2)
        delta = result["final_cash"] - 1000
        self.assertAlmostEqual(sum(t[-1] for t in result["curve"]), delta)
        self.assertAlmostEqual(sum(t[-1] for t in result["monthly"]), delta)
        self.assertAlmostEqual(result["trades"][0]["pnl"], delta)
        self.assertLess(result["curve"][-1][2], 0)

    def test_flat_run_omits_undefined_ratios(self):
        result = lab.describe(run_account(bars(candles(48)), 2))
        self.assertIsNone(result["sharpe"])
        self.assertIsNone(result["profit_factor"])
        self.assertFalse(result["trades"])

    def test_missing_replay_has_no_side_effects(self):
        with TemporaryDirectory() as temp, patch.object(dashboard, "REPORTS", Path(temp)):
            with self.assertRaises(HTTPException) as exc:
                app.simulation("full", "rolling", 2, 1000)
            self.assertEqual(exc.exception.status_code, 503)
            self.assertFalse(list(Path(temp).iterdir()))

    def test_quote_is_bounded_and_checks_direction(self):
        for side, stop in [("long", 99000), ("short", 101000)]:
            result = app.risk_quote(side, 100000, stop, 1000, .25)
            self.assertLessEqual(result["loss"], 2.5)
            self.assertGreater(result["loss"], 2.49)
            self.assertLessEqual(result["notional"], 1500)
            with self.assertRaises(HTTPException) as exc:
                app.risk_quote(side, 100000, 200000 - stop, 1000, .25)
            self.assertEqual(exc.exception.status_code, 422)

"""Synthetic checks of signal timing, exclusions and funded returns."""

import unittest

import numpy as np
import pandas as pd

from src.data.selective_breakout import DAY, HOUR, decisions, score
from src.data.signal_study import SPLIT


def history(side=1, start="2022-01-01"):
    index = pd.date_range(start, periods=90 * 24, freq="h", tz="UTC")
    price = 200. + side * (np.arange(len(index)) // 24)
    return pd.DataFrame({"open": price, "close": price, "low": price - .5, "high": price + .5,
                         "volume": 10., "funding": np.where(index.hour % 8 == 0, .0001, np.nan)},
                        index=index)


class SelectiveBreakoutTests(unittest.TestCase):
    def test_as_of_midnight_and_threshold_equality(self):
        bars = history()
        entry = bars.index[50 * 24 + 1]
        first = decisions(bars).loc[entry]
        self.assertTrue(first.confirmed)
        self.assertEqual(first.funding_cost_bp, 3)
        self.assertEqual(first.volume_median, 240)
        self.assertEqual(first.volatility_p90, 0)
        bars.loc[entry - HOUR:, "volume"] = 0
        bars.loc[entry - HOUR, "funding"] = .08
        bars.loc[entry - HOUR:, ["open", "high", "low", "close"]] *= 2
        pd.testing.assert_series_equal(first, decisions(bars).loc[entry])

    def test_filters_and_signed_funding(self):
        for side in (1, -1):
            bars = history(side)
            t = bars.index[49 * 24]
            entry = t + DAY + HOUR
            bars.loc[t, "funding"] = .001 * side
            self.assertFalse(decisions(bars).loc[entry, "funding_ok"])
            bars.loc[t, "funding"] *= -1
            self.assertTrue(decisions(bars).loc[entry, "funding_ok"])
            bars.loc[t, "volume"] = 9
            self.assertFalse(decisions(bars).loc[entry, "volume_ok"])
            bars.loc[t, "open"] += .1
            self.assertFalse(decisions(bars).loc[entry, "volatility_ok"])

    def test_skip_and_future_funding(self):
        for side in (1, -1):
            bars = history(side)
            bars.loc[bars.index[49 * 24], "volume"] = 0
            rows = score(bars)
            entry = rows.index[0]
            first = rows.iloc[0]
            self.assertFalse(first.confirmed)
            self.assertEqual(first.candidate_bp, 0)
            self.assertEqual(first.difference_bp, -first.net_bp)
            self.assertEqual(first.exit, rows.index[1])
            payments = bars.loc[entry + HOUR:first.exit].dropna(subset=["funding"])
            expected = -side * 10000 * (payments.open * payments.funding).sum() / bars.open[entry]
            self.assertAlmostEqual(first.funding_bp, expected)
            self.assertAlmostEqual(first.net_bp, first.gross_bp + expected - first.cost_bp)
            self.assertTrue((rows.cost_bp > 0).all())

    def test_excludes_unfinished_and_cross_period_holds(self):
        bars = history(start="2023-11-01")
        events = score(bars)
        self.assertLessEqual(events.exit.max(), bars.index[-1])
        self.assertFalse(((events.index < SPLIT) & (events.exit >= SPLIT)).any())
        self.assertIn(SPLIT + HOUR, events.index)

    def test_rejects_invalid_input(self):
        for field, value in (("funding", np.nan), ("volume", -1.), ("low", 300.)):
            bars = history()
            bars.loc[bars.index[0], field] = value
            with self.assertRaises(ValueError):
                decisions(bars)

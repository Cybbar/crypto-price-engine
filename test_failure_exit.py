"""Synthetic tests for the paired exit-only experiment."""

import unittest

import numpy as np
import pandas as pd

from src.data.failure_exit import HOUR, failure_exit, replay, summarize
from src.data.daily_breakout import score


def sample(side=1):
    times = pd.date_range("2022-01-01", periods=24 * 95, freq="h", tz="UTC")
    prices = 200. + side * (np.arange(len(times)) // 24)
    return pd.DataFrame(dict(open=prices, high=prices + .5, low=prices - .5, close=prices,
                             funding=np.where(times.hour % 8 == 0, .0001, np.nan)), index=times)


class FailureExitTests(unittest.TestCase):
    def test_first_strict_failure_and_delay(self):
        for side in (1, -1):
            bars = sample(side)
            t = bars.index[1]
            expiry = t + 168 * HOUR
            bars.loc[t - HOUR, "close"] = 200 - side
            bars.loc[t, "close"] = 200
            bars.loc[t + HOUR, "close"] = 200 - side
            bars.loc[t + 2 * HOUR, "close"] = 200 + side
            self.assertEqual(failure_exit(bars, t, expiry, side, 200), t + 3 * HOUR)
            bars.loc[t, "close"] = 200 - side
            self.assertEqual(failure_exit(bars, t, expiry, side, 200), t + 2 * HOUR)

    def test_final_failure_cannot_delay_expiry(self):
        bars = sample()
        start = bars.index[1]
        expiry = start + 168 * HOUR
        for offset, expected in [(2, expiry), (3, expiry - HOUR)]:
            bars.loc[expiry - offset * HOUR, "close"] = 199
            self.assertEqual(failure_exit(bars, start, expiry, 1, 200), expected)

    def test_original_entries_and_no_replacement(self):
        for side in (1, -1):
            bars = sample(side)
            original = score(bars)
            t = original.index[0]
            bars.loc[t, "close"] = bars.open[t] - side * 3
            bars.loc[t, "low" if side == 1 else "high"] = bars.close[t]
            result = replay(bars)
            self.assertEqual(result.index.tolist(), original.index.tolist())
            self.assertTrue(result.iloc[0].confirmed)
            self.assertEqual(result.iloc[0].exit, t + 2 * HOUR)
            self.assertEqual(result.iloc[0].failure_close, t + HOUR)
            self.assertAlmostEqual(result.iloc[0].candidate_bp, -30)
            self.assertEqual(result.index[1], t + 168 * HOUR)
            unchanged = result.loc[~result.early]
            self.assertTrue(unchanged.difference_bp.eq(0).all())

    def test_skips_and_summary(self):
        bars = sample()
        result = replay(bars)
        result.loc[result.index[0], ["confirmed", "exit", "baseline_bp", "candidate_bp"]] = [
            False, pd.NaT, 0., 0.]
        summary, decision = summarize(result, bars.index)
        self.assertEqual(summary.iloc[1].trades, len(result) - 1)
        self.assertAlmostEqual(summary.iloc[1].per_opportunity_bp, result.candidate_bp.mean())
        self.assertEqual(decision.early_exits.iloc[0], 0)
        self.assertFalse(decision.passes.iloc[0])
        bars.loc[bars.index[0], "funding"] = np.nan
        with self.assertRaisesRegex(ValueError, "funding"):
            replay(bars)

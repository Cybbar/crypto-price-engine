"""Offline timing and accounting tests for the hourly breakout retest."""

import unittest

import numpy as np
import pandas as pd

from src.data.multitimeframe import HOUR, net_bp, replay, summarize, timing


def candles(side):
    times = pd.date_range("2022-01-01", periods=170, freq="h", tz="UTC")
    price = 100 + 2 * side
    return pd.DataFrame(dict(open=price, high=price, low=price, close=price,
                             funding=np.nan), index=times)


class RetestTests(unittest.TestCase):
    def test_strict_close_first_touch_and_failure_timing(self):
        for side in (1, -1):
            bars = candles(side)
            t = bars.index
            bars.loc[t[0], ["high", "low", "close"]] = 100
            bars.loc[t[1:3], "low" if side > 0 else "high"] = 100
            bars.loc[t[2], "close"] = 100 - side  # before the delayed fill
            bars.loc[t[3], "close"] = 100
            bars.loc[t[4], "close"] = 100 - side
            self.assertEqual(timing(bars, t[1], t[-1], side, 100), (t[3], t[6]))
            bars.loc[t[5]:, "close"] = 100 + side
            self.assertEqual(timing(bars, t[1], t[-1], side, 100), (t[3], t[6]))

    def test_window_and_expiry_boundaries(self):
        bars = candles(1)
        t = bars.index
        bars.loc[t[24], "low"] = 100
        self.assertTrue(all(pd.isna(v) for v in timing(bars, t[1], t[-1], 1, 100)))
        bars.loc[t[23], "low"] = 100
        bars.loc[t[-3], "close"] = 99
        self.assertEqual(timing(bars, t[1], t[-1], 1, 100), (t[25], t[-1]))
        bars.loc[t[0], "low"] = 100
        self.assertEqual(timing(bars, t[1], t[-1], 1, 100), (t[2], t[-1]))

    def test_funding_after_entry_through_exit(self):
        bars = candles(1)
        t = bars.index
        bars.loc[t[[0, 8, 16, 24]], "funding"] = [.1, .001, .002, .1]
        for side in (1, -1):
            self.assertAlmostEqual(net_bp(bars, t[0], t[16], side), -30 - side * 30)

    def test_preserves_skips_and_decomposes_difference(self):
        times = pd.date_range("2022-01-01", periods=24 * 100, freq="h", tz="UTC")
        price = 200. + np.arange(len(times)) // 24
        bars = pd.DataFrame(dict(open=price, high=price + .5, low=price - .5, close=price,
                                 funding=np.where(times.hour % 8 == 0, .0001, np.nan)), index=times)
        bars.loc[times[50 * 24], "low"] = 248
        events = replay(bars)
        self.assertEqual(events.entry.count(), 1)
        self.assertEqual(events.entry.iloc[0], times[50 * 24 + 2])
        self.assertTrue((events.full_bp.iloc[1:] == 0).all())
        np.testing.assert_allclose(events.difference_bp,
                                   events.skip_bp + events.delay_bp + events.early_exit_bp)
        summary, review = summarize(events, bars.index)
        self.assertFalse(review.passes.iloc[0])
        self.assertAlmostEqual(summary.iloc[2].per_opportunity_bp, events.full_bp.mean())
        bars.loc[times[0], "funding"] = np.nan
        with self.assertRaisesRegex(ValueError, "funding"):
            replay(bars)

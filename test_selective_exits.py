"""Synthetic checks for hourly stop timing and matched policy comparisons."""

import unittest

import numpy as np
import pandas as pd

from src.data.selective_exits import POLICIES, intervals, replay, simulate, summarize
from src.data.selective_breakout import score
from test_selective_breakout import history


def window():
    times = pd.date_range("2025-01-01 01:00", periods=25, freq="h", tz="UTC")
    return pd.DataFrame({"open": 100., "high": 100., "low": 100., "funding": np.nan},
                        index=times)


class SelectiveExitTests(unittest.TestCase):
    def test_inside_bar_collision_and_gaps(self):
        for side in (1, -1):
            bars = window()
            t = bars.index[1]
            bars.loc[t, ["low", "high"]] = [80., 120.]
            result = simulate(bars, side, 5, "bracket")
            self.assertTrue(result["ambiguous"])
            self.assertEqual(result["exit_price"], 100 - 5 * side)
            bars.loc[t, "open"] = 100 - 7 * side
            result = simulate(bars, side, 5, "bracket")
            self.assertEqual(result["exit_price"], 100 - 7 * side)
            self.assertFalse(result["ambiguous"])
            bars.loc[t, "open"] = 100 + 12 * side
            result = simulate(bars, side, 5, "bracket")
            self.assertEqual(result["exit_price"], 100 + 10 * side)
            self.assertEqual(result["reason"], "target")

    def test_trail_uses_only_previously_completed_extremes(self):
        for side in (1, -1):
            bars = window()
            bars.loc[bars.index[0], "high" if side == 1 else "low"] = 100 + 7 * side
            bars.loc[bars.index[1], ["open", "high", "low"]] = 100 + 4 * side
            bars.loc[bars.index[2], "open"] = 100 + 3 * side
            bars.loc[bars.index[2], ["high", "low"]] = [103., 97.]
            result = simulate(bars, side, 5, "trailing")
            self.assertEqual(result["exit_bar"], bars.index[2])
            self.assertEqual(result["exit_price"], 100 + 2 * side)

    def test_payments_and_expiry(self):
        bars = window()
        bars.loc[bars.index[[0, 7, 15, 24]], "funding"] = [.1, .001, .002, .003]
        bars.loc[bars.index[7], ["high", "low"]] = [105., 95.]
        for side in (1, -1):
            result = simulate(bars, side, 5, "fixed")
            self.assertAlmostEqual(result["funding_bp"], -10 * side)
            self.assertEqual(result["reason"], "stop")
            bars.loc[bars.index[-1], ["high", "low"]] = [150., 50.]
            result = simulate(bars, side, 10, "bracket")
            self.assertEqual(result["reason"], "time")
            self.assertAlmostEqual(result["funding_bp"], -60 * side)
            self.assertAlmostEqual(result["net_bp"], -60 * side - 30)

    def test_paired_starts_previous_day_atr_and_reconciliation(self):
        bars = history()
        bars.loc[bars.index[49 * 24], "volume"] = 0
        events = score(bars)
        trades = replay(bars, events)
        chosen = events.loc[events.confirmed]
        for policy in POLICIES:
            self.assertEqual(trades[trades.policy == policy].index.tolist(), chosen.index.tolist())
        t = chosen.index[0]
        bars.loc[t.normalize(), "high"] *= 2
        changed = replay(bars, events)
        self.assertEqual(trades.loc[t].risk.tolist(), changed.loc[t].risk.tolist())
        summary, review = summarize(trades, events, bars.index)
        self.assertFalse(review.improved.any())
        self.assertAlmostEqual(summary.iloc[0].per_opportunity_bp, events.candidate_bp.mean())
        events.loc[t, "net_bp"] += 1
        with self.assertRaises(ArithmeticError):
            replay(bars, events)

    def test_paired_resampling(self):
        months = pd.date_range("2020-01-01", periods=48, freq="MS", tz="UTC")
        rows = pd.DataFrame([dict(entry=t, policy=p, net_bp=i + t.year)
                             for t in months for i, p in enumerate(POLICIES)]).set_index("entry")
        bounds = intervals(rows, months)
        np.testing.assert_allclose(bounds.low_bp, [1, 2, 3])
        np.testing.assert_allclose(bounds.high_bp, [1, 2, 3])
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            intervals(rows.iloc[:-1], months)

"""Synthetic checks for daily breakouts and paired confirmation results."""

import unittest

import numpy as np
import pandas as pd

from src.data.daily_breakout import compare, review, schedule, score, signals
from src.data.signal_study import SPLIT


def history(direction=1):
    index = pd.date_range("2022-01-01", periods=24 * 90, freq="h", tz="UTC")
    prices = 200. + direction * (np.arange(len(index)) // 24)
    return pd.DataFrame({"open": prices, "close": prices, "high": prices + .5,
                         "low": prices - .5, "funding": np.nan}, index=index)


class DailyBreakoutTests(unittest.TestCase):
    def test_completed_bars_only_and_exact_lookback(self):
        for direction in (1, -1):
            bars = history(direction)
            original = signals(bars)
            start = bars.index[50 * 24 + 1]
            self.assertEqual(original.index[0], start)
            self.assertTrue(original.side.eq(direction).all())
            self.assertTrue(original.confirmed.all())
            changed = bars.copy()
            changed.loc[start - pd.Timedelta(hours=1):, ["high", "low", "close"]] *= 2
            pd.testing.assert_series_equal(signals(changed).iloc[0], original.iloc[0])
            field = "high" if direction == 1 else "low"
            bars.loc[bars.index[29 * 24], field] = bars.close.iloc[49 * 24]
            self.assertNotIn(start, signals(bars).index)
            self.assertIn(start + pd.Timedelta(days=1), signals(bars).index)

    def test_schedule_reserves_skipped_windows_and_excludes_split_and_cutoff(self):
        dates = SPLIT + pd.to_timedelta([-7, -2, 0, 1, 6, 7, 14], unit="D")
        candidates = pd.DataFrame({"confirmed": [True, True, False, True, True, True, True]},
                                  index=dates)
        result = schedule(candidates, dates[-1])
        self.assertEqual(result.index.tolist(), [dates[2], dates[5]])

    def test_signed_funding_and_entry_exit_boundaries(self):
        for direction in (1, -1):
            bars = history(direction)
            i = 50 * 24 + 1
            bars.loc[bars.index[i], "funding"] = .05
            bars.loc[bars.index[i + 168], "funding"] = .001
            result = score(bars)
            first = result.iloc[0]
            self.assertAlmostEqual(first.funding_bp, -direction * 10 * first.exit_open / first.entry_open)
            self.assertAlmostEqual(first.net_bp, first.gross_bp + first.funding_bp - first.cost_bp)
            self.assertEqual(first.exit, result.index[1])
            self.assertAlmostEqual(result.funding_bp.iloc[1], 0)

    def test_skips_count_as_zero_not_replacement_trades(self):
        events = score(history())
        events.iloc[0, events.columns.get_loc("confirmed")] = False
        events.iloc[0, events.columns.get_loc("candidate_bp")] = 0.
        events["difference_bp"] = events.candidate_bp - events.net_bp
        summary = compare(events)
        filtered = summary.iloc[1]
        self.assertEqual(filtered.trades, len(events) - 1)
        self.assertAlmostEqual(filtered.per_opportunity_bp, events.net_bp.iloc[1:].sum() / len(events))
        self.assertAlmostEqual(filtered.difference_bp, -events.net_bp.iloc[0] / len(events))
        decision = review(events, summary, history().index)
        self.assertFalse(decision["passes"])
        self.assertTrue(np.isnan(decision["candidate_low_bp"]))

    def test_missing_hour_and_partial_first_day_rejected(self):
        bars = history()
        for bad in (bars.drop(bars.index[700]), bars.iloc[1:]):
            with self.assertRaises(ValueError):
                signals(bad)

    def test_paired_screen_needs_improvement_over_the_baseline(self):
        months = pd.date_range("2020-01-01", periods=84, freq="MS", tz="UTC")
        index = months.union(months + pd.Timedelta(days=8)).union(months + pd.Timedelta(days=16))
        events = pd.DataFrame({
            "confirmed": index.day != 17, "side": 1, "funding_bp": 0., "cost_bp": 30.,
        }, index=index)
        for skipped_net in (-50., 50.):
            events["net_bp"] = np.where(events.confirmed, 100., skipped_net)
            events["gross_bp"] = events.net_bp + events.cost_bp
            events["candidate_bp"] = events.net_bp.where(events.confirmed, 0.)
            events["difference_bp"] = events.candidate_bp - events.net_bp
            result = review(events, compare(events), index)
            self.assertAlmostEqual(result["candidate_low_bp"], 200 / 3)
            self.assertAlmostEqual(result["difference_high_bp"], -skipped_net / 3)
            self.assertEqual(result["passes"], skipped_net < 0)

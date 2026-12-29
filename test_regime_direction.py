"""Offline regression checks for the regime direction screen."""

import unittest

import numpy as np
import pandas as pd

from src.data.regime_direction import regimes, schedule_means, study
from src.data.signal_study import COST_BP, SPLIT


def synthetic_history():
    index = pd.date_range("2023-11-01", "2024-03-01", freq="h", tz="UTC")
    rng = np.random.default_rng(48)
    prices = 100 * np.exp(rng.normal(0, .005, len(index)).cumsum())
    frame = pd.DataFrame({"open": prices, "close": prices, "high": prices + 1,
                          "low": prices - 1, "funding": np.nan}, index=index)
    frame.loc[index.hour % 8 == 0, "funding"] = .0001
    return frame


class RegimeDirectionTests(unittest.TestCase):
    def test_partition_and_future_independence(self):
        frame = synthetic_history()
        up, groups = regimes(frame)
        self.assertFalse(groups["all"].iloc[:191].any())
        self.assertTrue(groups["all"].iloc[191:].all())
        count = sum(mask.astype(int) for name, mask in groups.items() if name != "all")
        np.testing.assert_array_equal(count, groups["all"])
        prefix = frame.loc[:SPLIT]
        earlier_up, earlier_groups = regimes(prefix)
        pd.testing.assert_series_equal(earlier_up, up.loc[:SPLIT])
        for name in groups:
            pd.testing.assert_series_equal(earlier_groups[name], groups[name].loc[:SPLIT])

    def test_daily_schedules_balance_sides_and_charge_costs_in_both_directions(self):
        funded = pd.Series([100., 200., -50., 30.])
        above = pd.Series([True, True, False, True])
        means = schedule_means(funded, above, ~above, np.array([0, 0, 0, 1]))
        self.assertEqual(means.loc[0, "follow_bp"], 100 - COST_BP)
        self.assertEqual(means.loc[0, "reverse_bp"], -100 - COST_BP)
        self.assertTrue(means.loc[1:].isna().all().all())

    def test_explicit_intervals_exclude_entry_funding_and_cross_split(self):
        frame = synthetic_history()
        summary, schedules = study(frame)
        self.assertEqual(len(summary), 7)
        self.assertEqual(len(schedules), 7 * 24)
        self.assertFalse(summary.supported.any())
        self.assertFalse(summary[["follow_passes", "reverse_passes"]].any().any())
        up, masks = regimes(frame)
        rows = []
        for i in range(len(frame) - 25):
            if not masks["all"].iat[i] or frame.index[i] < SPLIT <= frame.index[i + 25]:
                continue
            entry = frame.open.iat[i + 1]
            held = frame.iloc[i + 2:i + 26]
            net = (held.open.iat[-1] - entry - (held.open * held.funding).sum()) / entry
            rows.append((frame.index[i + 1].hour, up.iat[i], 10000 * net))
        actual = pd.DataFrame(rows, columns=["hour", "up", "net"])
        overall = summary.iloc[0]
        self.assertEqual(overall.n_a + overall.n_b, len(actual))
        daily = actual.groupby(["hour", "up"]).net.mean().unstack()
        expected = (daily[True] - daily[False]) / 2
        reference = schedules.loc[schedules.regime == "all"]
        np.testing.assert_allclose(reference.follow_bp, expected - COST_BP)
        np.testing.assert_allclose(reference.reverse_bp, -expected - COST_BP)

    def test_gap_is_rejected(self):
        frame = synthetic_history()
        with self.assertRaisesRegex(ValueError, "consecutive"):
            study(frame.drop(SPLIT))

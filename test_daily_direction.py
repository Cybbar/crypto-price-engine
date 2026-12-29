"""Synthetic tests for the offline BTCUSDT probability replay."""

import unittest

import numpy as np
import pandas as pd

from src.data.daily_direction import DAY, HOUR, START, daily_sample, replay, summarize


def sample():
    times = pd.date_range("2021-08-01", "2022-03-01", freq="h", tz="UTC")
    prices = 100 * np.exp(np.random.default_rng(77).normal(0, .004, len(times)).cumsum())
    return pd.DataFrame({"open": prices, "funding": np.where(times.hour % 8 == 0, .0001, np.nan)},
                        index=times)


class DailyDirectionTests(unittest.TestCase):
    def test_information_and_outcome_windows(self):
        bars = sample()
        t = START + HOUR
        bars.loc[t + DAY, "open"] = bars.loc[t, "open"]
        features, results = daily_sample(bars)
        self.assertEqual(results.loc[t, "up"], 0)
        self.assertAlmostEqual(features.loc[t, "move_24h"],
                               np.log(bars.open[t - HOUR] / bars.open[t - HOUR - DAY]))
        self.assertTrue((features.index.hour == 1).all())
        self.assertTrue((features.index.diff()[1:] == DAY).all())
        self.assertLessEqual(features.index[-1] + DAY, bars.index[-1])
        self.assertLess(results.loc[t, "target_bp"], 0)

    def test_changed_entry_and_future_prices_do_not_change_prediction(self):
        bars = sample()
        t = START + HOUR
        original = replay(bars)
        bars.loc[t:, "open"] *= 1.25
        changed = replay(bars)
        self.assertEqual(original.loc[t, "probability"], changed.loc[t, "probability"])
        self.assertEqual(original.loc[t, "prior"], changed.loc[t, "prior"])
        for month, group in original.groupby(pd.Grouper(freq="MS")):
            self.assertTrue((group.last_training_end < month).all())
            self.assertEqual(group.last_training_end.nunique(), 1)
            self.assertEqual(group.prior.nunique(), 1)

    def test_costs_and_short_history(self):
        rows = replay(sample())
        self.assertTrue((rows.net_bp < rows.funded_bp).all())
        expected = np.where(rows.probability > .5, rows.long_bp, rows.short_bp)
        np.testing.assert_allclose(rows.net_bp, expected)
        summary, annual = summarize(rows)
        self.assertEqual(annual.days.sum(), len(rows))
        self.assertTrue(np.isnan(summary.low.iloc[0]))
        self.assertFalse(summary.passed.iloc[0])
        self.assertAlmostEqual(summary.model_brier.iloc[0],
                               ((rows.up - rows.probability) ** 2).mean())

    def test_rejects_incomplete_history(self):
        bars = sample()
        with self.assertRaisesRegex(ValueError, "consecutive"):
            daily_sample(bars.drop(index=START))
        bars.loc[START, "funding"] = np.nan
        with self.assertRaisesRegex(ValueError, "funding"):
            daily_sample(bars)

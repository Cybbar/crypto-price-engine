"""Offline causal and boundary checks for the second experiment."""

import unittest

import numpy as np
import pandas as pd

from src.data.mean_reversion_experiment import (
    funding_permissions,
    reversal_signals,
    wilder_rsi,
)


def fixture():
    hours = pd.date_range("2020-01-01", periods=257, freq="h", tz="UTC")
    frame = pd.DataFrame({
        "timestamp": hours, "close": 100.0, "adx_14": 19.0, "atr_14": 1.0,
    })
    rates = pd.Series(np.nan, index=hours)
    rates.iloc[::8] = 0.0
    return frame, rates


class ReversalTests(unittest.TestCase):
    def test_wilder_seed_smoothing_and_flat_prices(self):
        rsi = wilder_rsi(pd.Series([1, 2, 1, 3, 2]), 3)
        self.assertTrue(rsi.iloc[:3].isna().all())
        self.assertAlmostEqual(rsi.iloc[3], 75)
        self.assertAlmostEqual(rsi.iloc[4], 100 * 6 / 11)
        self.assertEqual(wilder_rsi(pd.Series([2] * 15)).iloc[-1], 50)

    def test_rate_veto_counts_events_and_respects_sign(self):
        _, rates = fixture()
        rates.iloc[240] = 0.0005
        rates.iloc[248] = -0.0005
        allowed = funding_permissions(rates)
        self.assertFalse(allowed.iloc[:240].any().any())
        self.assertFalse(allowed.long.iloc[240:248].any())
        self.assertTrue(allowed.short.iloc[240:248].all())
        self.assertTrue(allowed.long.iloc[248:256].all())
        self.assertFalse(allowed.short.iloc[248:256].any())

    def test_extremes_range_funding_and_costs(self):
        for price, direction, adverse in [(95, "long", .001), (105, "short", -.001)]:
            with self.subTest(direction=direction):
                frame, rates = fixture()
                frame.loc[245, "close"] = price
                signal = direction + "_signal"

                def flags():
                    return [bool(data.loc[245, signal]) for _, data in reversal_signals(frame, rates)]

                self.assertEqual(flags(), [True] * 4)
                frame.loc[245, "adx_14"] = 20
                self.assertEqual(flags(), [True, False, False, False])
                frame.loc[245, "adx_14"] = 19
                rates.iloc[240] = adverse
                self.assertEqual(flags(), [True, True, False, False])
                rates.iloc[240] = 0
                frame.loc[245, "atr_14"] = .2
                self.assertEqual(flags(), [True, True, True, False])
                frame.loc[245, "atr_14"] = 1
                frame.loc[245, "close"] = 100.3 if price > 100 else 99.7
                self.assertEqual(flags(), [True, True, True, False])

    def test_future_rates_and_prices_cannot_change_entry(self):
        frame, rates = fixture()
        frame.loc[247, "close"] = 95
        before = dict(reversal_signals(frame.iloc[:248], rates.iloc[:248]))
        rates.iloc[248] = 0.005
        frame.loc[248:, "close"] = 110
        frame["open"] = 100
        frame.loc[248, "open"] = 200
        self.assertTrue(before["candidate"].long_signal.iloc[-1])
        for name, output in reversal_signals(frame, rates):
            cols = ["long_signal", "short_signal"]
            pd.testing.assert_frame_equal(before[name][cols], output.iloc[:248][cols])

    def test_funding_alignment_is_mandatory(self):
        frame, rates = fixture()
        with self.assertRaisesRegex(ValueError, "timestamps differ"):
            list(reversal_signals(frame, rates.shift(freq="h")))


if __name__ == "__main__":
    unittest.main()

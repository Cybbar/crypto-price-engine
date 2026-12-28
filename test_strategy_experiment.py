"""Synthetic timing and decision checks for pullback experiment 01."""

import unittest
from decimal import Decimal

import numpy as np
import pandas as pd

from src.data.account_backtest import prepare_bars, run_account
from src.data.strategy_experiment import failures, signals, four_hour_spread


def history(rows):
    times = pd.date_range("2025-01-01", periods=len(rows), freq="h", tz="UTC")
    frame = pd.DataFrame(rows, columns=["open", "high", "low", "close", "atr_14", "side"])
    frame["timestamp"] = times
    frame["long_signal"] = frame.side == 1
    frame["short_signal"] = frame.side == -1
    rates = pd.DataFrame({"timestamp": times[::8], "funding_rate": 0.0})
    return prepare_bars(frame, rates)


class StrategyTests(unittest.TestCase):
    def test_long_trailing_stop_only_tightens_after_close(self):
        bars = history([
            (100, 101, 99, 100, 2, 1),
            (100, 112, 98, 110, 2, 0),  # Low predates knowledge of the 106 stop.
            (110, 111, 107, 108, 6, 0),  # ATR expansion cannot lower it.
            (108, 109, 105, 108, 2, 0),
        ])
        trade = run_account(bars, 2, trail_atr=2).trades[0]
        self.assertEqual(trade["stop_price"], 96)
        self.assertEqual(trade["final_stop_price"], 106)
        self.assertEqual(trade["exit_price"], 106)
        self.assertEqual(trade["bars"], 3)

    def test_short_trailing_stop_preserves_gap_loss(self):
        bars = history([
            (100, 101, 99, 100, 2, -1),
            (100, 101, 89, 90, 2, 0),
            (97, 99, 90, 91, 2, 0),
        ])
        trade = run_account(bars, 2, trail_atr=2).trades[0]
        self.assertEqual(trade["stop_price"], 104)
        self.assertEqual(trade["final_stop_price"], 94)
        self.assertEqual(trade["exit_price"], 97)
        self.assertEqual(trade["exit_reason"], "stop_loss")

    def test_time_limit_and_cooldown_cross_midnight(self):
        bars = history([(100, 101, 99, 100, 2, 1)] * 99)
        result = run_account(bars, 2, trail_atr=2, horizon=72, cooldown=24)
        first, last = result.trades
        self.assertEqual(first["exit_reason"], "time_exit")
        self.assertEqual(first["exit_bar"], bars[72].timestamp)
        self.assertEqual(last["entry_bar"], bars[97].timestamp)
        self.assertEqual(last["exit_reason"], "end_of_data")
        self.assertEqual(result.summary["cooldown_blocks"], 24)
        self.assertEqual(result.summary["terminal_exits"], 1)

    def test_four_hour_candle_not_used_until_complete(self):
        timestamps = pd.date_range("2025-01-01", periods=204, freq="h", tz="UTC")
        candles = pd.DataFrame({"timestamp": timestamps, "close": 100})
        candles.loc[200:203, "close"] = [300, 310, 90, 95]
        spread = four_hour_spread(candles)
        self.assertTrue(spread.iloc[:199].isna().all())
        self.assertTrue((spread.iloc[199:203] == 0).all())
        self.assertLess(spread.iloc[203], 0)

    def test_future_changes_do_not_affect_prior_signals(self):
        close = 1000 + np.arange(700) * 0.6 + np.sin(np.arange(700) / 5) * 8
        frame = pd.DataFrame({
            "timestamp": pd.date_range("2025-01-01", periods=len(close), freq="h", tz="UTC"),
            "open": np.r_[close[0], close[:-1]], "high": close + 5,
            "low": close - 5, "close": close,
        })
        for short, full in zip(signals(frame.iloc[:502]), signals(frame), strict=True):
            self.assertTrue(short.long_signal.any())
            pd.testing.assert_frame_equal(short, full.iloc[:502])

    def test_cutoff_win_alone_cannot_pass(self):
        baseline = {"return_pct": -1, "max_drawdown_pct": -10}
        candidate = {"return_pct": 1, "max_drawdown_pct": -8, "completed": 10,
                     "net_without_cutoff": Decimal("-0.25")}
        self.assertEqual(failures(candidate, baseline, 10), ["nonpositive net"])
        candidate["net_without_cutoff"] = 1
        self.assertFalse(failures(candidate, baseline, 10))
        self.assertEqual(failures(candidate, baseline, 30), ["insufficient trades"])


if __name__ == "__main__":
    unittest.main()

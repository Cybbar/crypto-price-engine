"""Offline checks for scheduled open exits and daily breakout account sizing."""

import unittest
from decimal import Decimal

import pandas as pd

from src.data.account_backtest import run_account
from src.data.breakout_risk import HOLD, account_inputs, annual, audit
from src.data.order_flow_study import outcomes
from test_account_backtest import bars, candles
from test_daily_breakout import history


class ExpiryTests(unittest.TestCase):
    def test_funding_then_expiry_rollover_and_reentry_before_intrahour_low(self):
        frame = candles(4, "2026-01-01 22:00")
        frame.loc[0, "long_signal"] = True
        frame.loc[1, "short_signal"] = True
        frame.loc[2, "low"] = 97000
        replay = run_account(bars(frame, ".0001"), 1, horizon=1, exit_at_open=True)
        first, second = replay.trades
        self.assertEqual(first["exit_reason"], "time_exit")
        self.assertEqual(first["exit_price"], 100000)
        self.assertEqual(first["bars"], 1)
        self.assertEqual(first["funding"], -10 * first["quantity_btc"])
        self.assertEqual(second["funding"], 0)
        self.assertEqual(first["exit_bar"], second["entry_bar"])
        self.assertEqual(first["cash_after"], second["cash_before"])
        boundary = replay.equity[2]
        self.assertEqual(boundary["expired_trade_id"], 1)
        self.assertEqual(boundary["trade_id"], 2)
        self.assertEqual(boundary["daily_floor"], first["cash_after"] * Decimal(".985"))
        self.assertEqual(replay.summary["terminal_exits"], 0)

    def test_gap_through_stop_at_expiry_locks_same_day(self):
        frame = candles(4)
        frame.loc[:1, "long_signal"] = True
        frame.loc[2, ["open", "low"]] = [90000, 88000]
        replay = run_account(bars(frame), 1, horizon=1, exit_at_open=True)
        self.assertEqual(len(replay.trades), 1)
        self.assertEqual(replay.trades[0]["exit_reason"], "stop_loss")
        self.assertEqual(replay.trades[0]["exit_price"], 90000)
        self.assertEqual(replay.equity[2]["entry_action"], "locked")

    def test_stop_during_final_hour_and_no_close_lookahead(self):
        frame = candles(4)
        frame.loc[0, "short_signal"] = True
        frame.loc[2, "high"] = 103000
        frame.loc[3, ["high", "open"]] = [105000, 104000]
        result = run_account(bars(frame), 1, horizon=2, exit_at_open=True)
        self.assertEqual(result.trades[0]["exit_bar"], frame.timestamp[2])
        self.assertEqual(result.trades[0]["exit_price"], 102000)
        self.assertEqual(result.trades[0]["exit_reason"], "stop_loss")

    def test_open_expiry_is_opt_in_and_rejects_other_exit_types(self):
        frame = candles(4)
        frame.loc[0, "long_signal"] = True
        inputs = bars(frame)
        self.assertEqual(run_account(inputs, 1, horizon=1).trades[0]["exit_reason"], "end_of_data")
        for kwargs in ({"target_atr": 1}, {"trail_atr": 1}):
            with self.assertRaises(ValueError):
                run_account(inputs, 1, exit_at_open=True, **kwargs)


class BreakoutAccountTests(unittest.TestCase):
    def test_completed_daily_atr_and_schedule_for_both_sides(self):
        for direction in (1, -1):
            data = history(direction)
            data.loc[data.index.hour % 8 == 0, "funding"] = .0001
            start = data.index[45 * 24]
            entries, feed = account_inputs(data, start)
            result = run_account(feed, 2, horizon=HOLD, exit_at_open=True)
            self.assertEqual(entries.index.tolist(), [t["entry_bar"] for t in result.trades])
            first = result.trades[0]
            self.assertEqual(first["exit_bar"], entries.index[1])
            self.assertEqual(first["bars"], HOLD)
            self.assertEqual(first["signal_bar"].hour, 0)
            self.assertEqual(first["entry_bar"].hour, 1)
            self.assertEqual(list(annual(result))[0]["end_equity"], result.summary["final_cash"])
            forecasts = pd.DataFrame({"model_bp": 25, "benchmark_bp": 25}, index=entries.index)
            checks = audit(result, entries, forecasts, outcomes(data, HOLD))
            for row in checks.itertuples():
                self.assertAlmostEqual(row.stopped_bp, row.seven_day_bp, places=4)
            data.at[first["signal_bar"], "high"] = 5000
            _, changed = account_inputs(data, start)
            rerun = run_account(changed, 2, horizon=HOLD, exit_at_open=True)
            self.assertEqual(first["stop_price"], rerun.trades[0]["stop_price"])

    def test_blocked_signals_keep_reference_and_zero_exposure(self):
        data = history()
        data.loc[data.index.hour % 8 == 0, "funding"] = 0
        entries, feed = account_inputs(data, data.index[45 * 24])
        result = run_account(feed, 2, horizon=HOLD, exit_at_open=True, entry_scale=lambda *args: 0)
        estimates = pd.DataFrame({"model_bp": 100, "benchmark_bp": 25}, index=entries.index)
        checks = audit(result, entries, estimates, outcomes(data, HOLD))
        self.assertTrue(checks.action.eq("risk_block").all())
        self.assertTrue(checks.stopped_bp.eq(0).all())
        self.assertTrue(checks.seven_day_bp.gt(0).all())
        self.assertEqual(result.summary["final_cash"], 1000)

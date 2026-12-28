"""Offline account replay checks, including the real paper ledger in a temp directory."""

import sqlite3
import unittest
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pandas as pd

from src.data.account_backtest import prepare_bars, run_account
from src.paper.atomic_trade_open import open_paper_position
from src.paper.entry_costs import MAX_LEVERAGE, MAX_RISK_FRACTION, entry_prices
from src.paper.monitor_lock import exclusive_monitor_lock
from src.paper.paper_database import initialize_paper_database
from src.paper.paper_stop_loss import evaluate_stop_exit
from src.paper.sqlite_daily_risk import initialize_daily_risk_day
from src.paper.sqlite_monitor_heartbeat import record_verified_equity_check


def candles(count, start="2026-01-01 01:00"):
    return pd.DataFrame({
        "timestamp": pd.date_range(start, periods=count, freq="h", tz="UTC"),
        "open": 100000, "high": 100500, "low": 99500, "close": 100000,
        "atr_14": 2000, "long_signal": False, "short_signal": False,
    })


def bars(frame, rate=0):
    times = frame.timestamp[frame.timestamp.dt.hour % 8 == 0]
    events = pd.DataFrame({"timestamp": times + pd.Timedelta(milliseconds=1), "funding_rate": rate})
    return prepare_bars(frame, events)


class AccountReplayTests(unittest.TestCase):
    def test_sizes_include_fees_slippage_and_lot_rounding(self):
        for direction, stop in [("long", 98000), ("short", 102000)]:
            prices = entry_prices(direction, 100000, stop)
            sized = prices.size(1000, "0.001")
            self.assertEqual(sized.quantity, Decimal("0.002"))
            self.assertLessEqual(sized.stop_loss, 1000 * MAX_RISK_FRACTION)
            self.assertLessEqual(sized.notional, 1000 * MAX_LEVERAGE)
            self.assertGreater(prices.quote("0.003").stop_loss, 1000 * MAX_RISK_FRACTION)
            self.assertIsNone(prices.size(1000, "0.01"))
            self.assertLess(prices.size(500, "0.001").quantity, sized.quantity)

    def test_replay_matches_two_sqlite_stop_settlements(self):
        df = candles(4)
        df.loc[0, "long_signal"] = True
        df.loc[1, ["low", "short_signal"]] = [97500, True]
        df.loc[2, "high"] = 102500
        replay = run_account(bars(df), 1)
        self.assertEqual(len(replay.trades), 2)
        self.assertLess(replay.trades[1]["quantity_btc"], replay.trades[0]["quantity_btc"])
        with TemporaryDirectory() as tmp:
            db = Path(tmp) / "paper.sqlite3"
            initialize_paper_database(db, "1000")
            initialize_daily_risk_day(db)
            with exclusive_monitor_lock(db), patch(
                "src.paper.live_equity_check.fetch_validated_mark_price",
                return_value=(Decimal("100000"), 0.2),
            ):
                for trade, (direction, stop) in zip(
                    replay.trades, [("long", 98000), ("short", 102000)], strict=True
                ):
                    record_verified_equity_check(db)
                    opened = open_paper_position(
                        db, direction, direction, 100000, stop, trade["quantity_btc"]
                    )
                    self.assertEqual(Decimal(opened["filled_entry_price"]), trade["entry_fill"])
                    self.assertEqual(Decimal(opened["opening_fee_usdt"]), trade["opening_fee"])
                    status, balance = evaluate_stop_exit(db, stop)
                    self.assertEqual(status, "SETTLED")
                    self.assertEqual(Decimal(balance), trade["cash_after"])
                    with sqlite3.connect(db) as conn:
                        fill = conn.execute("SELECT exit_price FROM positions WHERE id=?",
                                            (direction,)).fetchone()[0]
                        amounts = conn.execute(
                            "SELECT amount FROM transactions WHERE position_id=? ORDER BY rowid",
                            (direction,),
                        ).fetchall()
                    self.assertEqual(Decimal(fill), Decimal(trade["exit_fill"]))
                    self.assertEqual([Decimal(x[0]) for x in amounts], [
                        -trade["opening_fee"], trade["realized_pnl"], -trade["closing_fee"],
                    ])

    def test_gap_locks_until_next_flat_utc_day(self):
        df = candles(5, "2026-01-01 20:00")
        df.loc[:3, "long_signal"] = True
        df.loc[2, ["open", "low"]] = [90000, 89500]
        result = run_account(bars(df), 1)
        self.assertEqual(result.trades[0]["exit_price"], 90000)
        self.assertTrue(result.equity[2]["locked"])
        self.assertEqual(result.equity[3]["entry_action"], "locked")
        self.assertEqual(result.equity[4]["entry_action"], "opened")
        self.assertFalse(result.equity[4]["locked"])
        self.assertEqual(result.summary["locked_days"], 1)
        self.assertLess(result.summary["max_drawdown_pct"], Decimal("-1.5"))

    def test_daily_risk_rejects_before_breaching_floor(self):
        df = candles(6)
        df["long_signal"] = True
        df["low"] = 97500
        result = run_account(bars(df), 1)
        self.assertEqual(len(result.trades), 3)
        self.assertEqual(result.summary["daily_blocks"], 2)
        self.assertEqual(result.equity[4]["entry_action"], "daily_budget")
        self.assertGreater(result.summary["final_cash"], 985)
        self.assertFalse(result.equity[4]["locked"])

    def test_overnight_funding_before_exit_and_no_overlapping_entries(self):
        for direction, sign in [("long", -1), ("short", 1)]:
            # Enter at 16:00, then hit the stop at midnight before the next entry.
            df = candles(11, "2026-01-01 15:00")
            df.loc[0, direction + "_signal"] = True
            df.loc[1:, "short_signal" if direction == "long" else "long_signal"] = True
            df.loc[9, "low" if direction == "long" else "high"] = 97500 if sign < 0 else 102500
            result = run_account(bars(df, "0.0001"), 1)
            trade = result.trades[0]
            self.assertEqual(trade["bars"], 9)
            self.assertEqual(trade["funding"], Decimal(sign) * trade["quantity_btc"] * 10)
            self.assertEqual(result.equity[1]["funding"], 0)
            self.assertEqual(result.equity[9]["funding"], trade["funding"])
            self.assertEqual(result.equity[9]["risk_day"], df.timestamp[0].date())
            self.assertEqual(result.equity[9]["entry_action"], "occupied")
            self.assertEqual(result.equity[10]["entry_action"], "opened")
            self.assertEqual(result.equity[10]["daily_floor"], trade["cash_after"] * Decimal("0.985"))
            self.assertEqual(result.summary["occupied_signals"], 8)

    def test_stop_first_next_open_and_signal_atr(self):
        df = candles(3)
        df.loc[0, "long_signal"] = True
        df.loc[1, ["open", "low", "high", "atr_14"]] = [101000, 98000, 106000, 6000]
        trade = run_account(bars(df), 1, 2).trades[0]
        self.assertEqual(trade["entry_price"], 101000)
        self.assertEqual(trade["exit_price"], 99000)
        self.assertEqual(trade["exit_reason"], "stop_loss")
        self.assertEqual(trade["bars"], 1)

    def test_research_exits_are_separate_from_stop_only(self):
        df = candles(5)
        df.loc[0, "short_signal"] = True
        df.loc[2, ["open", "low"]] = [95000, 94500]
        history = bars(df)
        trade = run_account(history, 1, 2).trades[0]
        self.assertEqual(trade["exit_reason"], "take_profit")
        self.assertEqual(trade["exit_price"], 95000)
        timed = run_account(history, 1, 2, horizon=1)
        self.assertEqual(timed.trades[0]["exit_reason"], "time_exit")
        self.assertEqual(timed.trades[0]["bars"], 1)
        stopped = run_account(history, 1)
        self.assertEqual(stopped.trades[0]["exit_reason"], "end_of_data")
        self.assertEqual(stopped.summary["terminal_trade_net_pnl"], stopped.summary["final_cash"] - 1000)

    def test_drawdown_includes_unrealized_losses_and_starting_equity(self):
        df = candles(4)
        df.loc[0, "long_signal"] = True
        df.loc[1, ["close", "low"]] = [98500, 98400]
        result = run_account(bars(df), 1)
        trough = result.equity[1]
        self.assertLess(trough["equity"], trough["cash"])
        self.assertEqual(result.summary["max_drawdown_pct"], (trough["equity"] / 1000 - 1) * 100)
        self.assertLess(trough["drawdown_pct"], result.summary["return_pct"])

    def test_invalid_signals_gaps_and_missing_payments_fail(self):
        df = candles(12)
        with self.assertRaises(ValueError):
            bars(df.drop(5))
        with self.assertRaises(ValueError):
            prepare_bars(df, pd.DataFrame(columns=["timestamp", "funding_rate"]))
        df.loc[0, ["long_signal", "short_signal"]] = True
        with self.assertRaises(ValueError):
            bars(df)

    def test_no_signals_or_insufficient_lot_preserve_balance(self):
        df = candles(4)
        self.assertEqual(run_account(bars(df), 1).summary["max_drawdown_pct"], 0)
        df["long_signal"] = True
        result = run_account(bars(df), 1, quantity_step="0.1")
        self.assertEqual(result.summary["size_blocks"], 3)
        self.assertEqual(result.summary["final_cash"], 1000)
        self.assertEqual(result.trades, [])


if __name__ == "__main__":
    unittest.main()

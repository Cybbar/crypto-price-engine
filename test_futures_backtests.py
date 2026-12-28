"""Deterministic fixtures for the three hourly futures strategies."""

import unittest
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pandas as pd

from src.data import audit_futures_backtests as audit
from src.data import backtest_futures_breakout as breakout
from src.data import backtest_futures_pullback as pullback
from src.data import walk_forward_futures_backtest as trend
from src.paper.atomic_trade_open import open_paper_position
from src.paper.atomic_trade_settlement import settle_position
from src.paper.monitor_lock import exclusive_monitor_lock
from src.paper.paper_database import initialize_paper_database
from src.paper.sqlite_daily_risk import initialize_daily_risk_day
from src.paper.sqlite_monitor_heartbeat import record_verified_equity_check

STRATEGIES = (trend, pullback, breakout)


def candles(size=120):
    return pd.DataFrame({
        "timestamp": pd.date_range("2025-01-01", periods=size, freq="h", tz="UTC"),
        "open": 100.0, "high": 100.5, "low": 99.5, "close": 100.0,
        "atr_14": 1.0, "adx_14": 30.0, "ema_20": 100.0, "ema_50": 99.0,
        "market_regime": "trending", "volatility_state": "normal",
    })


class FuturesBacktestTests(unittest.TestCase):
    def test_future_prices_do_not_change_earlier_signals(self):
        df = candles()
        df.loc[40, ["close", "high"]] = [102, 103]
        df.loc[41, ["close", "low"]] = [98, 97]
        for strategy in STRATEGIES:
            with self.subTest(strategy=strategy.__name__):
                signals = ["long_signal", "short_signal"]
                partial = strategy.generate_signals(df.iloc[:41].copy())
                full = strategy.generate_signals(df.copy())
                self.assertTrue(partial.long_signal.iloc[-1])
                pd.testing.assert_frame_equal(partial[signals], full.iloc[:41][signals])

    def test_drawdown_includes_starting_balance(self):
        for strategy in STRATEGIES:
            with self.subTest(strategy=strategy.__name__):
                drawdown = strategy.calculate_max_drawdown
                self.assertAlmostEqual(drawdown(pd.Series([-10.0])), -10)
                self.assertAlmostEqual(drawdown(pd.Series([-10.0, -10, 30])), -19)
                self.assertAlmostEqual(drawdown(pd.Series([20.0, -10, 5])), -10)
                self.assertAlmostEqual(drawdown(pd.Series([1.0, 2.0])), 0)

    def test_missing_hours_and_impossible_candles_are_rejected(self):
        with TemporaryDirectory() as directory:
            raw = Path(directory) / "candles.csv"
            regimes = Path(directory) / "regimes.csv"
            df = candles()
            df[["timestamp", "atr_14", "adx_14", "ema_20", "ema_50",
                "market_regime", "volatility_state"]].to_csv(regimes, index=False)
            prices = df[["timestamp", "open", "high", "low", "close"]].copy()
            bad_high = prices.copy()
            bad_high.loc[42, "high"] = 99.0
            for strategy in STRATEGIES:
                for issue, data in [("gap", prices.drop(42)), ("OHLC", bad_high)]:
                    with self.subTest(strategy=strategy.__name__, issue=issue):
                        data.to_csv(raw, index=False)
                        with patch.multiple(strategy, CANDLE_FILE=raw, REGIME_FILE=regimes):
                            with self.assertRaises(ValueError):
                                strategy.load_data()

    def test_signal_at_close_next_open_entry_and_no_overlap(self):
        df = candles(50)
        df["long_signal"] = True
        df.loc[0, "atr_14"] = 2.0
        df.loc[1, ["open", "high", "low", "close"]] = [101, 101, 100, 100]
        for strategy in STRATEGIES:
            with self.subTest(strategy=strategy.__name__):
                split = (1, 0, 50) if strategy is breakout else {
                    "fold": 1, "test_start": 0, "test_end": 50,
                }
                trades = strategy.run_fold(df, split, "long", 1, 2)
                self.assertEqual(len(trades), 2)
                first, second = trades
                self.assertEqual(first["entry_price"], 101)
                self.assertEqual(first["atr"], 2)
                self.assertEqual(first["entry_timestamp"], df.timestamp[1])
                self.assertEqual(first["exit_timestamp"], df.timestamp[24])
                self.assertEqual(first["exit_reason"], "time_exit")
                self.assertEqual(second["entry_timestamp"], df.timestamp[25])
                self.assertEqual(second["exit_timestamp"], df.timestamp[48])

    def test_both_hits_stop_first_and_gap_fills_at_open(self):
        for strategy in STRATEGIES:
            for side, stop, gap in [("long", 99, 96), ("short", 101, 104)]:
                with self.subTest(strategy=strategy.__name__, side=side):
                    df = candles(2)
                    df.loc[1, ["high", "low"]] = [105, 95]
                    result = strategy.simulate_trade(df, 100, 1, side, 1, 2)
                    self.assertEqual(result["exit_reason"], "stop_loss")
                    self.assertEqual(result["exit_price"], stop)
                    self.assertAlmostEqual(result["net_return_pct"], -1.3)
                    df.loc[1, "open"] = gap
                    result = strategy.simulate_trade(df, 100, 1, side, 1, 2)
                    self.assertEqual(result["exit_price"], gap)
                    self.assertAlmostEqual(result["net_return_pct"], -4.3)
                    df.loc[1, "open"] = 200 - gap
                    result = strategy.simulate_trade(df, 100, 1, side, 1, 2)
                    self.assertEqual(result["exit_reason"], "take_profit")
                    self.assertAlmostEqual(result["net_return_pct"], 3.7)


class AuditTests(unittest.TestCase):
    def test_funding_schedule_and_publication_offsets(self):
        df = candles(17)
        events = pd.DataFrame({
            "timestamp": df.timestamp.iloc[::8] + pd.Timedelta(milliseconds=5),
            "funding_rate": [0.001, -0.002, 0.003],
        })
        payments = audit.funding_per_btc(df, events)
        self.assertEqual(list(payments[::8]), [-0.1, 0.2, -0.3])
        self.assertEqual((payments != 0).sum(), 3)
        for invalid in [events.drop(8), pd.concat([events, events.iloc[:1]])]:
            with self.assertRaises(ValueError):
                audit.funding_per_btc(df, invalid)

    def test_replay_rejects_mistimed_entry_and_counts_boundary_funding(self):
        df = candles(25)
        df["long_signal"] = True
        split = {"fold": 1, "test_start": 0, "test_end": 25}
        trades = pd.DataFrame(trend.run_fold(df, split, "long", 1, 2))
        # One unit paid at entry, another at exit. Only the latter is included.
        funding = pd.Series(0.0, index=df.index)
        funding.loc[[1, 24]] = -1
        args = (
            trades, (1, "long", 1, 2), trend, df.index[:1].to_numpy(),
            pd.DatetimeIndex(df.timestamp), df[["open", "high", "low", "close"]].to_numpy(),
            df.atr_14.to_numpy(), funding.cumsum().to_numpy(),
        )
        payments, ambiguous = audit.verify_trades(*args)
        self.assertEqual(payments.tolist(), [-1.0])
        self.assertFalse(ambiguous.any())
        trades.loc[0, "entry_timestamp"] = df.timestamp[2]
        with self.assertRaisesRegex(ValueError, "timing"):
            audit.verify_trades(*args)

    def test_fill_costs_match_long_and_short_paper_settlements(self):
        for direction, sign, stop in [("long", 1, "98000"), ("short", -1, "102000")]:
            with self.subTest(direction=direction), TemporaryDirectory() as directory:
                db = Path(directory) / "paper.sqlite3"
                initialize_paper_database(db, "1000")
                initialize_daily_risk_day(db)
                with exclusive_monitor_lock(db), patch(
                    "src.paper.live_equity_check.fetch_validated_mark_price",
                    return_value=(Decimal("100000"), 0.2),
                ):
                    record_verified_equity_check(db)
                    opened = open_paper_position(db, "example", direction, "100000", stop, "0.001")
                    status, balance = settle_position(db, "example", "101000")
                self.assertEqual(status, "SETTLED")
                # The raw entry notional is 100 USDT, so USDT P&L equals percent return.
                self.assertAlmostEqual(
                    float(balance) - 1000, audit.fill_return_pct(100000, 101000, sign)
                )
                self.assertAlmostEqual(
                    float(opened["estimated_stop_loss_usdt"]),
                    -audit.fill_return_pct(100000, float(stop), sign),
                )


if __name__ == "__main__":
    unittest.main()

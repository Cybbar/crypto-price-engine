"""Synthetic checks for offline entry sizing and reporting."""

import unittest
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd

from src.data.account_backtest import Replay, run_account
from src.data import adaptive_risk
from src.data.adaptive_risk import (
    drawdown_scale, estimates_for, policies, risk_metrics, volatility_scale,
)
from src.paper.entry_costs import MAX_LEVERAGE, MAX_RISK_FRACTION
from test_account_backtest import bars, candles


class AdaptiveRiskTests(unittest.TestCase):
    def test_thresholds_including_recovery(self):
        for cash, scale in [(1000, 1), (950, .5), (900, .25), (800, .25), (951, 1)]:
            self.assertEqual(drawdown_scale(cash, 1000), scale)
        for estimate, scale in [(0, 1), (25, 1), (50, .5), (100, 0), (120, 0)]:
            self.assertEqual(volatility_scale(estimate), scale)
        self.assertGreater(volatility_scale(99.99), 0)
        for invalid in (-1, float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                volatility_scale(invalid)

    def test_only_one_hour_estimates_at_entry_time_affect_scale(self):
        frame = candles(5)
        frame["long_signal"] = True
        frame.loc[3, "low"] = 97500
        history = bars(frame)
        opens = frame.set_index("timestamp").open
        predictions = pd.DataFrame({
            "start": frame.timestamp, "hours": 1, "benchmark_bp": 25,
            "model_bp": [0, 100, 50, 120, 25], "actual_bp": 200,
        })
        mixed = pd.concat([predictions.assign(hours=4, model_bp=200), predictions.iloc[::-1]])
        estimates = estimates_for(history, opens, mixed)
        scales = policies(estimates)
        result = run_account(history, 1, entry_scale=scales["adaptive"])
        self.assertEqual([row["entry_action"] for row in result.equity],
                         [None, "risk_block", "opened", "occupied", "opened"])
        self.assertEqual(result.trades[0]["bars"], 2)
        self.assertEqual(result.trades[0]["exit_reason"], "stop_loss")
        self.assertEqual(risk_metrics(result)["risk_blocks"], 1)
        self.assertEqual(result.equity[2]["entry_scale"], .5)
        self.assertEqual(scales["adaptive"](frame.timestamp[2], 900, 1000), .125)
        self.assertEqual(scales["rolling"](frame.timestamp[2], 900, 1000), .25)
        self.assertEqual(run_account(history, 1, entry_scale=scales["original"]).summary,
                         run_account(history, 1).summary)

    def test_forecast_gaps_duplicates_and_price_mismatch_fail_closed(self):
        frame = candles(3)
        history = bars(frame)
        opens = frame.set_index("timestamp").open
        predictions = pd.DataFrame({
            "start": frame.timestamp, "hours": 1, "benchmark_bp": 25, "model_bp": 30,
        })
        for bad in (predictions.iloc[1:], pd.concat([predictions, predictions]),
                    predictions.assign(benchmark_bp=-1), predictions.assign(model_bp=float("nan"))):
            with self.assertRaises(ValueError):
                estimates_for(history, opens, bad)
        with self.assertRaisesRegex(ValueError, "prices disagree"):
            estimates_for(history, opens + 1, predictions)

    def test_scaled_limits_preserve_real_ledger_and_daily_floor(self):
        for direction in ("long", "short"):
            frame = candles(2)
            frame.loc[0, direction + "_signal"] = True
            result = run_account(bars(frame), 1, entry_scale=lambda *args: .5)
            trade = result.trades[0]
            self.assertEqual(trade["cash_before"], 1000)
            self.assertEqual(result.equity[1]["daily_floor"], 985)
            self.assertLessEqual(trade["estimated_stop_loss"], 500 * MAX_RISK_FRACTION)
            self.assertLessEqual(trade["quantity_btc"] * trade["entry_fill"], 500 * MAX_LEVERAGE)
            self.assertEqual(result.summary["final_cash"], 1000 + trade["net_pnl"])
            small = run_account(bars(frame), 1, quantity_step=".002", entry_scale=lambda *args: .5)
            self.assertEqual(small.equity[1]["entry_action"], "below_lot")
            self.assertIsNone(risk_metrics(small)["net_per_risk"])

    def test_gap_locks_then_drawdown_reduces_next_day_size(self):
        frame = candles(5, "2026-01-01 20:00")
        frame["long_signal"] = True
        frame.loc[2, ["open", "low"]] = [70000, 69500]
        result = run_account(bars(frame), 1, entry_scale=lambda t, cash, peak: drawdown_scale(cash, peak))
        self.assertEqual(result.equity[3]["entry_action"], "locked")
        self.assertIsNone(result.equity[3]["entry_scale"])
        self.assertEqual(result.equity[4]["entry_action"], "opened")
        self.assertEqual(result.equity[4]["entry_scale"], .5)

    def test_invalid_policy_cannot_raise_limits(self):
        frame = candles(2)
        frame.loc[0, "long_signal"] = True
        for value in (1.01, -1, float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                run_account(bars(frame), 1, entry_scale=lambda *args: value)

    def test_daily_tail_uses_closes_and_rounds_day_count_up(self):
        dates = pd.date_range("2026-01-01", periods=21, tz="UTC")
        times = [dates[0], dates[0] + pd.Timedelta(hours=1), *dates[1:]]
        values = [100, 900] + [855] * 20
        equity = [{"bar": t, "equity": Decimal(v), "entry_action": None}
                  for t, v in zip(times, values, strict=True)]
        result = Replay({"initial_cash": Decimal(1000), "final_cash": Decimal(855)}, [], equity)
        metrics = risk_metrics(result)
        self.assertEqual(metrics["worst_day_pct"], -10)
        self.assertEqual(metrics["worst_5pct_mean_pct"], -7.5)

    def test_replay_writes_five_separate_accounts_without_overwriting(self):
        frame = candles(8)
        frame["long_signal"] = True
        strategy = SimpleNamespace(load_data=lambda: frame, generate_signals=lambda x: x,
                                   INITIAL_TRAIN_FRACTION=.5, HORIZON=24,
                                   EXIT_COMBINATIONS=[(1, 2)])
        predictions = pd.DataFrame({
            "start": frame.timestamp, "hours": 1, "benchmark_bp": 25, "model_bp": 100,
        })
        with TemporaryDirectory() as tmp:
            funding = Path(tmp) / "funding.csv"
            funding.write_text("timestamp,funding_rate\n2026-01-01T08:00:00Z,0.0001\n")
            output = Path(tmp) / "run"
            with patch.multiple(adaptive_risk, STRATEGIES={"sample": strategy},
                                FUNDING_FILE=funding, hourly_history=lambda: frame.set_index("timestamp"),
                                forecast=lambda opens: (predictions, None)):
                summary = adaptive_risk.experiment(output).set_index("policy")
                with self.assertRaises(FileExistsError):
                    adaptive_risk.experiment(output)
            self.assertEqual(len(summary), 5)
            self.assertEqual(summary.loc["adaptive", "risk_blocks"], 3)
            self.assertEqual(summary.loc["adaptive", "trades"], 0)
            self.assertEqual(len(pd.read_csv(output / "equity.csv.gz")), 20)
            self.assertEqual(len(pd.read_csv(output / "trades.csv")), 4)

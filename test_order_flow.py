"""Offline synthetic checks for data matching, forecast timing and net results."""

import unittest

import numpy as np
import pandas as pd

from src.data.order_flow_inputs import flow_bars, match_history
from src.data.order_flow_study import (
    HOUR, START, features, intervals, net_observations, outcomes, paired_forecasts,
)


def sample():
    times = pd.date_range("2021-12-01", "2022-02-05", freq="h", tz="UTC")
    rng = np.random.default_rng(42)
    prices = 100 * np.exp(rng.normal(0, .004, len(times)).cumsum())
    bars = pd.DataFrame({"open": prices, "volume": 10., "buy": rng.uniform(0, 10, len(times)),
                         "funding": np.nan}, index=times)
    bars.loc[times[::8], "funding"] = .0001
    return bars


class DataTests(unittest.TestCase):
    def test_taker_field_and_bounds(self):
        raw = pd.DataFrame([[1609459200000, 100, 101, 95, 99, 8, 0, 900, 7, 3, 300, 0]])
        self.assertEqual(flow_bars(raw).buy.iloc[0], 3)
        raw.iloc[0, 9] = 9
        with self.assertRaisesRegex(ValueError, "Invalid taker"):
            flow_bars(raw)
        raw.iloc[0, 9] = 3
        raw.iloc[0, 2] = 98
        with self.assertRaisesRegex(ValueError, "price range"):
            flow_bars(raw)

    def test_reconciliation_requires_independent_confirmation(self):
        original = sample().iloc[:3].assign(high=105., low=95., close=100.)
        history = original.drop(columns="buy")
        verified = original.drop(columns="funding")
        archive = verified.copy()
        archive.iloc[0, archive.columns.get_loc("volume")] = 50
        resolved, audit = match_history(history, archive, verified)
        self.assertEqual(audit.corroboration.tolist(), ["local"])
        self.assertEqual(resolved.volume.iloc[0], 10)
        self.assertEqual(archive.volume.iloc[0], 50)
        _, audit = match_history(history, archive, archive)
        self.assertEqual(audit.corroboration.tolist(), ["archive"])
        with self.assertRaisesRegex(ValueError, "Unverified"):
            match_history(history, archive, verified.iloc[1:])
        with self.assertRaisesRegex(ValueError, "corroborating"):
            match_history(history, archive, verified.assign(volume=20))
        with self.assertRaisesRegex(ValueError, "dates"):
            match_history(history, archive.iloc[::-1], verified)


class ForecastTests(unittest.TestCase):
    def test_volume_windows_use_only_completed_bars_and_weight_by_btc(self):
        bars = sample()
        interval = pd.date_range(START - 5 * HOUR, periods=4, freq="h")
        bars.loc[interval, "volume"] = [2, 1, 1, 6]
        bars.loc[interval, "buy"] = [1, 1, 1, 0]
        prior = features(bars).loc[START]
        self.assertAlmostEqual(prior.imbalance_4h, -.4)
        self.assertAlmostEqual(prior.imbalance_1h, -1)
        self.assertAlmostEqual(prior.return_1h, bars.open[START-HOUR]/bars.open[START-2*HOUR]-1)
        bars.loc[START-HOUR:, ["volume", "buy", "funding"]] = [200, 200, .09]
        bars.loc[START:, "open"] *= 10
        pd.testing.assert_series_equal(prior, features(bars).loc[START])
        bars.loc[interval, ["volume", "buy"]] = 0.
        self.assertEqual(features(bars).loc[START, "imbalance_4h"], 0)

    def test_refit_excludes_targets_that_touch_the_forecast_month(self):
        bars = sample()
        frame = paired_forecasts(bars, 24)
        t = pd.Timestamp("2022-02-01", tz="UTC")
        self.assertEqual(frame.loc[t, "last_label_end"], t - HOUR)
        self.assertEqual(frame.index[-1], bars.index[-1] - 24 * HOUR)
        bars.loc[t:, "open"] *= 3
        bars.loc[t:, "volume"] = 40
        changed = paired_forecasts(bars, 24, start=t)
        for field in ["control_bp", "flow_bp"]:
            self.assertAlmostEqual(frame.loc[t, field], changed.loc[t, field])
        with self.assertRaisesRegex(ValueError, "consecutive"):
            paired_forecasts(bars.drop(bars.index[5]), 24)

    def test_fees_slippage_and_exit_funding_are_signed(self):
        bars = sample().iloc[:3].copy()
        bars["open"] = [100, 95, 110]
        bars["funding"] = [.05, np.nan, .001]
        result = outcomes(bars, 2)
        self.assertAlmostEqual(result.target_bp.iloc[0], 989)
        self.assertTrue(result.iloc[1:].isna().all().all())
        for side, direction in [("long", 1), ("short", -1)]:
            entry = 100 * (1 + .0005 * direction)
            exit_fill = 110 * (1 - .0005 * direction)
            net = direction * (exit_fill - entry - .11) - (entry + exit_fill) * .001
            self.assertAlmostEqual(result[side + "_bp"].iloc[0], net * 100)

    def test_no_overlap_and_no_selection_at_exact_cost(self):
        rows = pd.DataFrame({"hours": 4, "flow_bp": [30., 31., -40., 50., 31., -42.],
                             "long_bp": 10., "short_bp": 20.},
                            index=pd.date_range(START, periods=6, freq="h"))
        self.assertEqual(net_observations(rows, "flow").dropna().to_dict(),
                         {rows.index[1]: 10., rows.index[5]: 20.})

    def test_month_resampling_preserves_paired_errors_and_missing_observations(self):
        rows = pd.DataFrame({"flow_net_bp": 5., "target_bp": 10., "flow_bp": 9., "control_bp": 8.},
                            index=pd.date_range(START, periods=30, freq="MS"))
        result = intervals(rows)
        self.assertEqual(result["gain_low_pct"], 50.)
        self.assertEqual(result["net_high_bp"], 5.)
        result = intervals(rows.assign(flow_net_bp=np.nan))
        self.assertTrue(np.isnan(result["net_low_bp"]))


if __name__ == "__main__":
    unittest.main()

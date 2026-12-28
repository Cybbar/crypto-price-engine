"""Synthetic checks for input alignment and the exploratory signal screen."""

import gzip
import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
import pandas as pd

from src.data import fetch_signal_samples as samples
from src.data.signal_inputs import interest_change, liquidation_flow
from src.data.signal_study import contrasts, estimate, holm, outcomes, study


def sample(count=1000, start="2022-01-01"):
    times = pd.date_range(start, periods=count, freq="h", tz="UTC")
    frame = pd.DataFrame({
        "open": 100., "high": 101., "low": 99., "close": 100., "volume": 10.,
        "funding": np.nan, "oi_change": np.nan, "liq_total": np.nan, "liq_net": np.nan,
    }, index=times)
    frame.loc[times[::8], "funding"] = 0.
    return frame


class InputTests(unittest.TestCase):
    def test_retry_corrupt_download_and_reuse_only_valid_file(self):
        day = date(2022, 5, 1)
        blob = gzip.compress(b"exchange,symbol,timestamp,local_timestamp,side,price,amount\n")
        with TemporaryDirectory() as tmp, patch.object(samples, "SAMPLES", Path(tmp)), \
                patch.object(samples.subprocess, "check_output", side_effect=[blob[:-5], blob]) as fetch, \
                patch("builtins.print"):
            self.assertTrue(samples.download_liquidations(day))
            self.assertEqual(samples.liquidation_file(day)[1].read_bytes(), blob)
            self.assertTrue(samples.download_liquidations(day))
            self.assertEqual(fetch.call_count, 2)

    def test_interest_uses_exact_observations_and_never_bridges_gaps(self):
        day = date(2022, 5, 1)
        rows = pd.DataFrame({
            "symbol": "BTCUSDT", "sum_open_interest": [100, 105, 108, 112],
            "create_time": [f"{day} {h:02d}:55:00" for h in [0, 2, 4, 5]],
        })
        duplicate = pd.concat([rows, rows.iloc[:1]])
        delta = interest_change(duplicate, day)
        self.assertEqual(delta.count(), 1)
        self.assertAlmostEqual(delta.iloc[4], .08)
        conflict = pd.concat([rows, rows.iloc[:1].assign(sum_open_interest=99)])
        with self.assertRaises(ValueError):
            interest_change(conflict, day)

    def test_liquidations_use_receipt_hour_and_exclude_bad_hours(self):
        day = date(2022, 5, 1)
        midnight = pd.Timestamp(day, tz="UTC").value // 1000
        rows = pd.DataFrame({
            "exchange": "binance-futures", "symbol": ["BTCUSDT"] * 4 + ["ETHUSDT"],
            "timestamp": midnight, "local_timestamp": midnight + np.array([1, 1, 2, 2, 3]) * 3600000000,
            "side": ["sell", "buy", "buy", "buy", "sell"],
            "price": [100, 120, 125, 0, 50], "amount": [3, 2, 1, 1, 1],
        })
        flow = liquidation_flow(rows, day)
        self.assertEqual(len(flow), 1)
        self.assertEqual(flow.index[0].hour, 1)
        self.assertEqual(flow.liq_net.iloc[0], 60)
        self.assertEqual(flow.liq_total.iloc[0], 540)


class SignalTests(unittest.TestCase):
    def test_measurement_starts_at_next_open_and_includes_exit_funding_only(self):
        frame = sample(6)
        frame["open"] = [300, 100, 90, 110, 100, 100]
        frame["funding"] = [0, .01, 0, .001, 0, 0]
        raw, funded = outcomes(frame, 2)
        self.assertAlmostEqual(raw.iloc[0], 1000)
        self.assertAlmostEqual(funded.iloc[0], 989)
        self.assertTrue(raw.iloc[-3:].isna().all())

    def test_split_crossing_is_purged(self):
        frame = sample(30, "2023-12-31 12:00")
        raw, _ = outcomes(frame, 4)
        self.assertTrue(raw.iloc[:7].notna().all())
        self.assertTrue(raw.iloc[7:12].isna().all())
        self.assertTrue(raw.iloc[12:25].notna().all())

    def test_funding_uses_preceding_events_and_is_not_forward_filled(self):
        frame = sample()
        frame.loc[frame.index[::8], "funding"] = np.tile([.001, -.001], 63)[:125]
        frame.loc[frame.index[720], "funding"] = -.0021
        positive, negative = contrasts(frame)["direction", "funding"]
        self.assertFalse(positive.iloc[:720].any() or negative.iloc[:720].any())
        self.assertTrue(positive.iloc[720])
        self.assertFalse(positive.iloc[721])

    def test_constant_funding_history_cannot_define_a_z_score(self):
        frame = sample()
        frame.loc[frame.index[::8], "funding"] = .0001
        frame.loc[frame.index[[0, 8, 16, 800]], "funding"] = [-.0012, .0015, -.0002, .001]
        groups = contrasts(frame)
        for kind in ("direction", "magnitude"):
            for indicator in groups[kind, "funding"]:
                self.assertFalse(indicator.iloc[800])

    def test_breakout_excludes_current_bar_and_future_information(self):
        frame = sample()
        frame.loc[frame.index[300], ["low", "close", "volume"]] = [95., 96., 1.]
        prior = contrasts(frame.iloc[:301])
        self.assertTrue(prior["direction", "price_volume"][0].iloc[-1])
        frame.loc[frame.index[301]:, ["open", "low", "high", "volume", "close"]] *= 3
        for name, pair in contrasts(frame).items():
            for complete, prefix in zip(pair, prior[name], strict=True):
                pd.testing.assert_series_equal(complete.iloc[:301], prefix)

    def test_month_clustering_and_equal_side_weighting(self):
        y = np.array([50., -20., 40., -10., 50., -20.])
        months = np.repeat([1, 2, 3], 2)
        a = y > 0
        stats = estimate(y, y, a, ~a, months, True)
        self.assertAlmostEqual(stats["effect_bp"], 95 / 3)
        self.assertAlmostEqual(stats["net_bp"], 95 / 3 - 30)
        self.assertAlmostEqual(stats["se_bp"], np.sqrt(125 / 9))
        magnitude = estimate(y, y, a, ~a, months, False)
        self.assertAlmostEqual(magnitude["effect_bp"], 30)
        self.assertTrue(np.isnan(magnitude["net_bp"]))
        with self.assertRaises(ValueError):
            estimate(y, y, a, a, months, True)

    def test_holm_includes_unavailable_tests(self):
        np.testing.assert_allclose(holm([.02, .004, np.nan, .021]), [.06, .016, 1, .06])
        result = study(sample())
        self.assertEqual(len(result), 36)
        self.assertFalse(result.passes.any())
        self.assertFalse(result.supported.any())

    def test_hourly_gaps_fail_closed(self):
        frame = sample()
        with self.assertRaisesRegex(ValueError, "contiguous"):
            study(frame.drop(frame.index[9]))


if __name__ == "__main__":
    unittest.main()

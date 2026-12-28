"""Offline checks for the futures volatility replay and prospective log."""

import json
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
import pandas as pd

from src.data import volatility_forward as forward
from src.data import volatility_schedule as schedule
from src.data.volatility_forecast import (
    HORIZONS, HOUR, START, errors, evaluate, forecast, gain_interval, validate_opens,
)


def sample():
    times = pd.date_range("2021-11-01", "2022-02-02", freq="h", tz="UTC")
    values = 100 * np.exp(np.random.default_rng(9).normal(0, .005, len(times)).cumsum())
    return pd.Series(values, index=times, name="open").rename_axis("timestamp")


class ReplayTests(unittest.TestCase):
    def test_benchmark_and_future_prices_have_disjoint_windows(self):
        prices = sample()
        output, fits = forecast(prices)
        self.assertEqual(len(fits), 2 * len(HORIZONS))
        self.assertTrue((fits.last_label_end == fits.month - HOUR).all())
        self.assertTrue((fits.iloc[:, 4:] >= 0).all().all())
        for h, rows in output.groupby("hours"):
            first = rows.iloc[0]
            self.assertEqual(first.start, START)
            self.assertEqual(rows.actual_bp.isna().sum(), h + 1)
            actual = abs(prices[START + h * HOUR] / prices[START] - 1)
            trailing = [abs(prices[START - j * HOUR] / prices[START - (j + h) * HOUR] - 1)
                        for j in range(1, 169)]
            self.assertAlmostEqual(first.actual_bp, actual * 10_000)
            self.assertAlmostEqual(first.benchmark_bp, np.mean(trailing) * 10_000)

    def test_prediction_matches_truncated_history_across_month_boundary(self):
        prices = sample()
        start = pd.Timestamp("2022-02-01", tz="UTC")
        before, fits = forecast(prices[prices.index < start], start)
        prices.loc[start:] *= 3
        after, later_fits = forecast(prices, start)
        pd.testing.assert_frame_equal(fits, later_fits)
        for column in ("benchmark_bp", "model_bp"):
            np.testing.assert_allclose(before[column], after.loc[after.start == start, column])

    def test_inputs_reject_gaps_duplicates_misalignment_and_bad_prices(self):
        prices = sample()
        for bad in (prices.drop(prices.index[50]), pd.concat([prices, prices.tail(1)]),
                    prices.shift(freq="1min"), prices.tz_localize(None), prices * 0, prices * np.inf):
            with self.assertRaises(ValueError):
                validate_opens(bad)
        with self.assertRaisesRegex(ValueError, "insufficient"):
            forecast(prices, prices.index[200])

    def test_scoring_is_paired_and_requires_mature_targets(self):
        rows = pd.DataFrame({"benchmark_bp": [1, 3], "model_bp": [4, 3], "actual_bp": [5, 3]})
        result = errors(rows)
        self.assertAlmostEqual(result["benchmark_rmse_bp"], np.sqrt(8))
        self.assertEqual(result["model_mae_bp"], .5)
        self.assertEqual(result["model_bias_bp"], -.5)
        self.assertEqual(result["gain_pct"], 75)
        self.assertEqual(result["model_top_actual_bp"], 5)
        with self.assertRaises(ValueError):
            errors(rows.assign(actual_bp=np.nan))
        self.assertTrue(np.isnan(errors(rows.assign(benchmark_bp=rows.actual_bp))["gain_pct"]))

    def test_bootstrap_resamples_paired_months_and_enforces_support(self):
        rows = pd.DataFrame({
            "start": pd.date_range("2022-01-01", periods=24, freq="MS", tz="UTC"),
            "hours": 1, "model_bp": 3., "actual_bp": 4., "benchmark_bp": 2.,
        })
        self.assertEqual(gain_interval(rows), (24, 50, 50))
        self.assertTrue(evaluate(rows)[0].passes.item())
        self.assertFalse(evaluate(rows.iloc[:-1])[0].passes.item())
        self.assertFalse(evaluate(rows.assign(model_bp=1.))[0].passes.item())


class ProspectiveTests(unittest.TestCase):
    def test_download_retries_a_timeout_without_reusing_partial_data(self):
        timeout = subprocess.CalledProcessError(28, "curl", output=b"partial")
        with patch.object(forward.subprocess, "check_output", side_effect=[timeout, b"complete"]), \
                patch.object(forward.time, "sleep") as sleep, patch("builtins.print"):
            self.assertEqual(forward.download("https://example.invalid"), b"complete")
            sleep.assert_called_once_with(15)
        with patch.object(forward.subprocess, "check_output", side_effect=timeout) as fetch, \
                patch.object(forward.time, "sleep"), patch("builtins.print"):
            with self.assertRaises(subprocess.CalledProcessError):
                forward.download("https://example.invalid")
            self.assertEqual(fetch.call_count, 3)

    def test_log_does_not_replace_a_historical_report(self):
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            report = directory / "summary.csv"
            report.write_text("existing report")
            with self.assertRaisesRegex(ValueError, "empty directory"):
                forward.run(directory)
            self.assertEqual(report.read_text(), "existing report")

    def test_extension_checks_boundary_and_discards_unfinished_fields(self):
        prices = sample()
        tail = prices.iloc[-4:]
        data = [[t.value // 1_000_000, x, "unused"] for t, x in tail.items()]
        with patch.object(forward.subprocess, "check_output", return_value=json.dumps(data)):
            extended = forward.fetch_opens(prices.iloc[:-3], prices.index[-1])
            pd.testing.assert_series_equal(extended, prices, check_freq=False)
        data[0][1] += 1
        with patch.object(forward.subprocess, "check_output", return_value=json.dumps(data)):
            with self.assertRaisesRegex(ValueError, "boundary"):
                forward.fetch_opens(prices.iloc[:-3], prices.index[-1])

    def test_no_backdating_and_no_scoring_before_the_ending_open(self):
        prices = sample()
        prefix = prices[prices.index < START]
        with self.assertRaisesRegex(ValueError, "window changed"):
            forward.issue(prefix, lambda: START)
        values = forward.issue(prefix, lambda: START - HOUR / 2)
        self.assertTrue(forward.score(values, prefix).actual_bp.isna().all())
        partial = forward.score(values, prices.loc[:START + 4 * HOUR])
        self.assertEqual(partial.actual_bp.notna().tolist(), [True, True, False, False])
        self.assertAlmostEqual(partial.actual_bp.iloc[1], 10_000 * abs(prices[START + 4 * HOUR] / prices[START] - 1))
        for invalid in (values.assign(issued=START), pd.concat([values, values]), values.iloc[:-1],
                        values.assign(model_bp=-1), values.assign(benchmark_bp=np.nan)):
            with self.assertRaisesRegex(ValueError, "Invalid"):
                forward.score(invalid, prices)

    def test_repeated_run_preserves_predictions_and_does_not_fill_missed_hours(self):
        prices = sample()
        history = prices.loc[:START - 2 * HOUR].to_frame()
        with TemporaryDirectory() as tmp, patch("builtins.print"), \
                patch.object(forward, "hourly_history", return_value=history), \
                patch.object(forward, "fetch_opens", side_effect=lambda prev, t: prices.loc[:t]) as fetch:
            directory = Path(tmp)
            forward.run(directory, now=lambda: START - HOUR)
            saved = next((directory / "issued").glob("*.csv"))
            original = saved.read_bytes()
            with patch.object(forward, "forecast", side_effect=AssertionError):
                forward.run(directory, now=lambda: START - HOUR / 2)
            forward.run(directory, now=lambda: START + 4 * HOUR)
            self.assertEqual(saved.read_bytes(), original)
            self.assertEqual(len(list((directory / "issued").glob("*.csv"))), 2)
            forward.run(directory, offline=True)
            self.assertEqual(fetch.call_count, 3)
            summary = pd.read_csv(directory / "summary.csv")
            self.assertEqual(summary.n.tolist(), [1, 1, 0, 0])
            self.assertEqual(summary.pending.tolist(), [1, 1, 2, 2])
            self.assertEqual(summary.missed_starts.tolist(), [4, 4, 4, 4])
            self.assertEqual(pd.Timestamp(summary.prices_through.iloc[0]), START + 4 * HOUR)
            self.assertTrue(summary.model_rmse_bp.iloc[:2].notna().all())
            self.assertTrue(summary.model_rmse_bp.iloc[2:].isna().all())


class ScheduleTests(unittest.TestCase):
    def test_add_remove_and_reinstall_leave_unrelated_jobs_unchanged(self):
        original = b"# an existing comment\nPATH=/usr/bin\n0 12 * * * echo keep\n"
        updated = schedule.edited(original, install=True)
        self.assertEqual(updated, original + schedule.job())
        self.assertEqual(schedule.edited(updated, install=True), updated)
        self.assertEqual(schedule.edited(updated, install=False), original)
        self.assertEqual(schedule.edited(original, install=False), original)
        self.assertTrue(schedule.job().startswith(b"5 * * * * "))

    def test_changed_job_cannot_be_duplicated_or_removed(self):
        other = schedule.job().replace(b"5 *", b"15 *", 1)
        for install in (True, False):
            with self.assertRaises(ValueError):
                schedule.edited(other, install)
        with self.assertRaises(ValueError):
            schedule.job(Path("/tmp/project%name"))

    def test_concurrent_crontab_edit_stops_install_after_dry_run(self):
        with patch.object(schedule, "read_crontab", side_effect=[b"", b"# changed\n"]), \
                patch.object(schedule.subprocess, "run") as command, TemporaryDirectory() as tmp, \
                patch.object(schedule, "ROOT", Path(tmp)):
            with self.assertRaisesRegex(RuntimeError, "changed"):
                schedule.manage("install")
            command.assert_called_once_with(["/usr/bin/crontab", "-n", "-"],
                                            input=schedule.job(), check=True)


if __name__ == "__main__":
    unittest.main()

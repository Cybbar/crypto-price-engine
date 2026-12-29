"""Validate prospective reporting with controlled prices and a simulated clock."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pandas as pd
from fastapi import HTTPException

from src.api import app
from src.data import volatility_forward as forward
from src.data.volatility_forecast import HOUR, HORIZONS
from src.data.volatility_status import read_status

START = pd.Timestamp("2026-12-28 15:00", tz="UTC")


def synthetic_snapshot(offsets, through):
    # A flat price gives zero absolute returns. Forecast errors are known.
    starts = pd.DatetimeIndex([START + i * HOUR for i in offsets])
    records = pd.DataFrame({
        "start": starts.repeat(4), "hours": list(HORIZONS) * len(starts),
        "model_bp": 10., "benchmark_bp": 20.,
    })
    records["issued"] = records.start - HOUR / 2
    index = pd.date_range(START - HOUR, START + through * HOUR, freq="h")
    scores = forward.score(records, pd.Series(100., index=index))
    return forward.validation_snapshot(scores, index[-1])


class ForecastStatusTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.root / "validation.json"
        self.enterContext(patch.object(app, "FORECAST_REPORT", self.path))

    def save(self, snapshot):
        self.path.write_text(snapshot.model_dump_json())

    def test_waiting_for_first_result_and_hourly_grace_period(self):
        self.save(synthetic_snapshot([0], -1))
        current = read_status(self.path, START - HOUR / 4)
        self.assertEqual(current["collector_state"], "CURRENT")
        self.assertEqual(current["trailing_missing_starts"], 0)
        self.assertTrue(current["research_only"])
        self.assertFalse(current["real_trading_enabled"])
        self.assertEqual(pd.Timestamp(current["next_outcome"]), START + HOUR)
        self.assertTrue(all(h["review"] is None for h in current["horizons"]))
        self.assertEqual(read_status(self.path, START)["collector_state"], "AWAITING_UPDATE")
        self.assertEqual(read_status(self.path, START + HOUR / 4)["collector_state"], "STALE")
        with self.assertRaisesRegex(ValueError, "future"):
            read_status(self.path, START - HOUR)

    def test_rescoring_cannot_refresh_a_stalled_collector(self):
        self.save(synthetic_snapshot([0], 12))
        status = read_status(self.path, START + 12 * HOUR)
        self.assertEqual(status["collector_state"], "STALE")
        self.assertEqual([h["completed"] for h in status["horizons"]], [1, 1, 1, 0])

    def test_trailing_gaps_begin_at_deadline_and_stop_at_review_boundary(self):
        self.save(synthetic_snapshot([0, 2], 1))
        before = read_status(self.path, START + 2.9 * HOUR)
        self.assertEqual(before["trailing_missing_starts"], 0)
        due = read_status(self.path, START + 3 * HOUR)
        self.assertEqual(due["trailing_missing_starts"], 1)
        late = read_status(self.path, START + 730 * HOUR)
        self.assertEqual(late["missed_starts"], 1)
        self.assertEqual(late["trailing_missing_starts"], 728)
        self.assertEqual(late["review"]["trailing_missing_starts"], 717)

    def test_gaps_leave_non_overlapping_starts_anchored_to_clock(self):
        self.save(synthetic_snapshot([0, 2, 3, 5, 8, 12, 13], 12))
        status = read_status(self.path, START + 12 * HOUR + HOUR / 2)
        four = status["horizons"][1]
        self.assertEqual(status["missed_starts"], 7)
        self.assertEqual(four["review"]["n"], 5)
        self.assertEqual(four["non_overlapping"]["n"], 2)
        self.assertEqual(four["review"]["gain_pct"], 50.)
        self.assertEqual(four["review"]["model_bias_bp"], 10.)

    def test_first_review_stops_at_720_hours_and_waits_for_final_open(self):
        self.save(synthetic_snapshot(range(744), 742))
        early = read_status(self.path, START + 742 * HOUR + HOUR / 2)
        self.assertFalse(early["review"]["window_closed"])
        self.assertEqual(early["horizons"][-1]["review"]["n"], 719)
        self.save(synthetic_snapshot(range(801), 799))
        late = read_status(self.path, START + 799 * HOUR + HOUR / 2)
        self.assertTrue(late["review"]["window_closed"])
        self.assertEqual(late["starts"], 801)
        self.assertEqual(late["review_starts"], 720)
        self.assertEqual([h["review"]["n"] for h in late["horizons"]], [720] * 4)
        self.assertEqual([h["non_overlapping"]["n"] for h in late["horizons"]], [720, 180, 60, 30])

    def test_perfect_benchmark_has_no_relative_gain(self):
        rows = pd.DataFrame({"benchmark_bp": [1.], "actual_bp": [1.], "model_bp": [3.]})
        self.assertIsNone(forward.compare(rows).gain_pct)

    def test_api_reads_an_independent_snapshot_and_rejects_invalid_data(self):
        self.save(synthetic_snapshot([0], -1))
        with patch.object(app, "datetime") as clock, patch.object(app.sqlite3, "connect") as database:
            clock.now.return_value = START - HOUR / 4
            self.assertEqual(app.get_forecast_status()["collector_state"], "CURRENT")
            database.assert_not_called()
        snapshot = json.loads(self.path.read_text())
        snapshot["horizons"].pop()
        for payload in (json.dumps(snapshot), "{", None):
            if payload is None:
                self.path.unlink()
            else:
                self.path.write_text(payload)
            with self.assertRaises(HTTPException) as error:
                app.get_forecast_status()
            self.assertEqual(error.exception.status_code, 503)
            self.assertNotIn(str(self.root), error.exception.detail)

    def test_changed_or_missing_forecast_cannot_replace_published_scores(self):
        archive = self.root / "issued"
        archive.mkdir()
        first = archive / "20261228T15.csv"
        values = pd.DataFrame({"start": START, "issued": START - HOUR / 2, "hours": HORIZONS,
                               "model_bp": 10., "benchmark_bp": 20.})
        values.to_csv(first, index=False)
        values.to_csv(self.root / "scores.csv", index=False)
        self.assertEqual(len(forward.read_issued(self.root)), 4)
        values.assign(model_bp=12.).to_csv(first, index=False)
        with self.assertRaisesRegex(ValueError, "changed"):
            forward.read_issued(self.root)
        first.unlink()
        with self.assertRaisesRegex(ValueError, "missing"):
            forward.read_issued(self.root)


if __name__ == "__main__":
    unittest.main()

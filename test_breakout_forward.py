"""Offline checks for prospective daily breakout logging."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pandas as pd

from src.data import breakout_forward as forward
from src.data import volatility_schedule as scheduler
from src.data.daily_breakout import HOLD
from src.data.volatility_forecast import HOUR
from test_daily_breakout import history


def sample():
    bars = history()
    bars.index = bars.index - bars.index[50 * 24] + forward.FIRST - HOUR
    bars.index.name = "timestamp"
    bars.loc[bars.index.hour % 8 == 0, "funding"] = 0.
    return bars


class BreakoutForwardTests(unittest.TestCase):
    def test_download_checks_overlapping_closed_candle_and_funding(self):
        data = sample()
        # Start with a 23:00 candle and append the next day's first two hours.
        window = data.iloc[23:26]
        candles = [[t.value // 1000000, row.open, row.high, row.low, row.close,
                    1, 0, 0, 0, .5, 0, 0] for t, row in window.iterrows()]
        rates = [{"symbol": "BTCUSDT", "fundingTime": candles[1][0], "fundingRate": "0"}]
        boundary = data.index[26]
        with patch.object(forward, "download", side_effect=[json.dumps(candles), json.dumps(rates)]):
            updated = forward.extend(data.iloc[:24], boundary)
            self.assertEqual(updated.index[-1], boundary - HOUR)
            self.assertEqual(updated.funding.iloc[24], 0)
        with patch.object(forward, "download", side_effect=[json.dumps(candles), "[]"]):
            with self.assertRaisesRegex(ValueError, "funding"):
                forward.extend(data.iloc[:24], boundary)
        candles[0][2] += 1
        with patch.object(forward, "download", side_effect=[json.dumps(candles), json.dumps(rates)]):
            with self.assertRaisesRegex(ValueError, "Revised"):
                forward.extend(data.iloc[:24], boundary)

    def test_completed_only_immutable_retry_and_gap(self):
        bars = sample()
        target = forward.FIRST
        with TemporaryDirectory() as tmp, patch("builtins.print"):
            root = Path(tmp)
            def update(t):
                completed = bars.loc[:t.floor("h") - HOUR]
                completed.to_csv(root / "history.csv")
                forward.run(root, now=lambda: t)
            update(target - 2 * HOUR)
            self.assertFalse((root / "scores.csv").exists())
            update(target - HOUR / 2)
            saved = next((root / "issued").glob("*.json"))
            body = saved.read_bytes()
            self.assertEqual(json.loads(body)["decision"], "LONG")
            update(target - HOUR / 4)
            self.assertEqual(saved.read_bytes(), body)
            update(target + forward.DAY)
            update(target + 2 * forward.DAY - HOUR)
            update(target + 8 * forward.DAY - HOUR)
            scores = pd.read_csv(root / "scores.csv")
            self.assertEqual(scores.decision.tolist(), ["LONG", "RESERVED", "RESERVED"])
            self.assertEqual(scores.state.tolist(), ["COMPLETE", "NO_ENTRY", "NO_ENTRY"])
            self.assertEqual(scores.exit_reason.iloc[0], "time_exit")
            self.assertEqual(scores.confirmed_bp.iloc[0], scores.stopped_bp.iloc[0])
            saved.write_bytes(body.replace(b"LONG", b"SHORT"))
            with self.assertRaisesRegex(ValueError, "disagrees"):
                update(target + 8 * forward.DAY - HOUR / 2)

    def test_deadline_and_partial_day(self):
        bars = sample()
        target = forward.FIRST
        self.assertTrue(forward.decisions(bars.loc[:target - 3 * HOUR]).empty)
        days = forward.decisions(bars.loc[:target - 2 * HOUR])
        self.assertEqual(days.index.tolist(), [target])
        with TemporaryDirectory() as tmp, self.assertRaisesRegex(ValueError, "window"):
            forward.issue(Path(tmp), days, target, lambda: target)

    def test_gap_stop_and_ignored_exit_candle_low(self):
        bars = sample()
        start = forward.FIRST
        record = {"decision": "LONG", "entry": start.isoformat(), "side": 1,
                  "atr": 1, "stop_atr": 2, "hold_hours": HOLD}
        bars.at[start + HOLD * HOUR, "low"] = 10
        self.assertEqual(forward.score(bars.loc[:start], record)["state"], "PENDING")
        self.assertEqual(forward.score(bars, record)["exit_reason"], "time_exit")
        bars.loc[start + HOUR, ["open", "low"]] = [200, 199]
        result = forward.score(bars, record)
        self.assertEqual(result["exit"], start + HOUR)
        self.assertEqual(result["exit_reason"], "stop_loss")
        self.assertLess(result["stopped_bp"], -2000)
        record["decision"] = "UNCONFIRMED"
        self.assertEqual(forward.score(bars, record)["stopped_bp"], 0.)

    def test_no_breakout_and_unconfirmed_reservation(self):
        bars = sample()
        boundary = forward.FIRST - 2 * HOUR
        bars.at[boundary, "close"] = bars.at[boundary, "low"]
        days = forward.decisions(bars)
        self.assertEqual(days.decision.iloc[0], "NO_BREAKOUT")
        bars.loc[boundary, ["low", "close"]] = [100, 100]
        days = forward.decisions(bars)
        self.assertEqual(days.decision.iloc[0], "UNCONFIRMED")
        self.assertEqual(days.decision.iloc[1], "RESERVED")

    def test_schedulers_are_independent(self):
        original = scheduler.job()
        updated = scheduler.edited(original, True, breakout=True)
        self.assertEqual(updated, original + scheduler.job(breakout=True))
        self.assertEqual(scheduler.edited(updated, True, breakout=True), updated)
        self.assertEqual(scheduler.edited(updated, False, breakout=True), original)
        self.assertEqual(scheduler.edited(updated, False), scheduler.job(breakout=True))
        with self.assertRaises(ValueError):
            scheduler.edited(updated.replace(b"15,45", b"30"), True, breakout=True)

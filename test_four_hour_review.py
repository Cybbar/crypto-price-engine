import unittest

import pandas as pd

from src.data.four_hour_review import episodes, event_metrics, find_matches


class FourHourReviewTests(unittest.TestCase):
    def test_chained_gaps_and_exact_day_boundary(self):
        index = pd.Timestamp("2022-01-01", tz="UTC") + pd.to_timedelta([0, 23, 46, 70], unit="h")
        self.assertEqual(episodes(index).tolist(), [1, 1, 1, 2])
        for invalid in (index[::-1], index[[0, 0]]):
            with self.assertRaises(ValueError):
                episodes(invalid)
        events = pd.DataFrame(dict(net_bp=[1, 2, 3, 10], side=1, episode=episodes(index)))
        metrics = event_metrics(events)
        self.assertEqual(metrics["first_mean_bp"], 5.5)
        self.assertEqual(metrics["omit_one_min_bp"], 2)
        self.assertEqual(metrics["omit_one_max_bp"], 10)
        self.assertEqual(metrics["without_best_three_bp"], 1)

    def test_radius_excludes_same_episode_and_includes_boundary(self):
        index = pd.date_range("2022-01-01", periods=6, freq="h", tz="UTC")
        reference = pd.DataFrame(dict(episode=[1, 1, 2], side=[1, 1, -1]), index=index[:3])
        features = pd.DataFrame(dict(x=[0, 1, 5, 9, 10, 0]), index=index)
        matches = find_matches(reference, features, index[3:])
        self.assertEqual(matches.index.tolist(), [index[3], index[5]])
        self.assertEqual(matches.radius.tolist(), [4, 4])
        self.assertEqual(matches.side.tolist(), [-1, 1])
        self.assertEqual(matches["first"].tolist(), [True, False])
        with self.assertRaises(ValueError):
            find_matches(reference, features, index[2:])

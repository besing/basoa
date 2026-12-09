import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from discover import BatchPaused, RequestBudget


class QueueTests(unittest.TestCase):
    def test_retry_after_survives_restart(self):
        with tempfile.TemporaryDirectory() as work, patch("discover.ROOT", Path(work)):
            with patch("discover.time.time", return_value=1000):
                with self.assertRaises(BatchPaused):
                    RequestBudget("api").defer("rate limited", "120")
            restarted = RequestBudget("api")
            with patch("discover.time.time", return_value=1119):
                with self.assertRaises(BatchPaused):
                    restarted.before_request()
            with patch("discover.time.time", return_value=1120):
                restarted.before_request()

    def test_budget_counts_network_attempts(self):
        with tempfile.TemporaryDirectory() as work, patch("discover.ROOT", Path(work)):
            budget = RequestBudget("media", limit=1)
            budget.before_request()
            with self.assertRaises(BatchPaused):
                budget.before_request()


class DiscoveryCacheTests(unittest.TestCase):
    def test_geo_recomputes_distance_and_filters_shared_results(self):
        hits = [
            {"pageid": 1, "lat": 40.01, "lon": -3, "dist": 1},
            {"pageid": 2, "lat": 41, "lon": -3, "dist": 1},
        ]
        from discover import geo

        with patch("discover._geo_query", return_value=hits):
            result = geo((40, -3), 5000)
        self.assertEqual([hit["pageid"] for hit in result], [1])
        self.assertGreater(result[0]["dist"], 1000)

    def test_metadata_reuse_keeps_route_coordinates_separate(self):
        from discover import metadata

        page = {"imageinfo": [{"width": 1500, "height": 1200}]}
        with tempfile.TemporaryDirectory() as work, patch("discover.CACHE", Path(work)):
            with patch("discover.api", return_value={"query": {"pages": {"1": page}}}) as api:
                first = metadata([{"pageid": 1, "lat": 40, "lon": -3}])
                second = metadata([{"pageid": 1, "lat": 41, "lon": -3}])
            api.assert_called_once()
        self.assertEqual(first[0]["coordinates"], [(40, -3)])
        self.assertEqual(second[0]["coordinates"], [(41, -3)])

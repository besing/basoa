import gzip
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from discover import offline_geo
from offline_geo import build


HEADER = b"""CREATE TABLE `geo_tags` (
  `gt_id` int NOT NULL,
  `gt_page_id` int NOT NULL,
  `gt_globe` varbinary(32) NOT NULL,
  `gt_primary` tinyint NOT NULL,
  `gt_lat` decimal(11,8),
  `gt_lon` decimal(11,8)
);
INSERT INTO `geo_tags` VALUES
"""


class OfflineDiscoveryTests(unittest.TestCase):
    def test_build_query_and_cache_file_namespace(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            dump = root / "dump.gz"
            index = root / "places.sqlite"
            with gzip.open(dump, "wb") as stream:
                stream.write(HEADER + b"""(1,1,'earth',1,40.01,-3,NULL,NULL,'name (with comma, and \\'quote)',NULL,NULL,NULL,NULL),
(2,1,'earth',1,40.02,-3,NULL,NULL,NULL,NULL,NULL,NULL,NULL),
(3,2,'earth',1,40,-3,NULL,NULL,NULL,NULL,NULL,NULL,NULL),
(4,3,'earth',1,70,-3,NULL,NULL,NULL,NULL,NULL,NULL,NULL);
""")
            self.assertEqual(build(dump, index), 3)
            pages = {"1": {"ns": 6, "title": "File:Mountain.jpg"},
                     "2": {"ns": 14, "title": "Category:Mountains"}}
            with patch("discover.CACHE", root), patch("discover.api", return_value={"query": {"pages": pages}}) as api:
                hits = offline_geo((40, -3), 5000, index)
                self.assertEqual(offline_geo((40, -3), 5000, index), hits)
                api.assert_called_once()
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0]["lat"], 40.01)
            self.assertEqual(hits[0]["title"], "File:Mountain.jpg")

import unittest
from .grouping import StationGroups


def stop(name='Matiko-Bilbao', longitude=-2.92555, latitude=43.268994, modes=None, **extra):
    return dict(name=name, longitude=longitude, latitude=latitude, modes=modes or ['train'], feed_id='euskotren', **extra)


class StationGroupingTests(unittest.TestCase):
    def test_matiko_platforms_share_one_marker_and_centroid_is_not_weighted_by_outings(self):
        groups = StationGroups()
        first = groups.get(stop())
        second = groups.get(stop(longitude=-2.925537, latitude=43.269054))
        self.assertIs(first, second)
        groups.get(stop())
        self.assertEqual(len(groups.groups), 1)
        self.assertEqual(len(first['positions']), 2)

    def test_modes_and_distant_same_named_stations_stay_separate(self):
        groups = StationGroups()
        train = groups.get(stop())
        self.assertIsNot(train, groups.get(stop(modes=['bus'])))
        self.assertIsNot(train, groups.get(stop(modes=['metro'])))
        self.assertIsNot(train, groups.get(stop(latitude=43.3)))

    def test_shared_parent_groups_differently_named_platforms(self):
        groups = StationGroups()
        first = groups.get(stop(name='Station platform 1', parent_station='station'))
        self.assertIs(first, groups.get(stop(name='Station platform 2', parent_station='station', latitude=43.269054)))

    def test_normalization_and_bus_directions(self):
        groups = StationGroups()
        first = groups.get(stop())
        self.assertIs(first, groups.get(stop(name='MATIKO – BILBAO', latitude=43.269054)))
        first_bus = groups.get(stop(modes=['bus']))
        self.assertIsNot(first_bus, groups.get(stop(modes=['bus'], latitude=43.269054)))

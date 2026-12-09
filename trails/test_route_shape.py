from django.contrib.gis.geos import LineString, MultiLineString
from django.test import SimpleTestCase

from trails.route_shape import returns_to_trailhead


class RouteShapeTests(SimpleTestCase):
    def test_return_distance_and_connected_sections(self):
        start = (0, 0)
        junction = (0.02, 0)
        near = (0, 0.0044)
        far = (0, 0.0046)
        branch = (0.02, -0.02)
        cases = [
            ("close finish", [(start, junction, near)], True),
            ("distant finish", [(start, junction, far)], False),
            ("branched with a close finish", [(start, junction, branch), (near, junction)], True),
            ("branched with distant finishes", [(start, junction, branch), (far, junction)], False),
            ("disconnected section near the start", [(start, junction), (near, branch)], False),
            ("loop split across sections", [(start, junction), (junction, branch, start)], True),
            ("two branches leaving the trailhead", [(start, junction), (start, branch)], False),
        ]
        for label, sections, expected in cases:
            with self.subTest(label=label):
                geometry = MultiLineString(*(LineString(section) for section in sections), srid=4326)
                self.assertEqual(returns_to_trailhead(geometry), expected)

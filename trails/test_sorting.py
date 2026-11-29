from django.contrib.gis.geos import LineString, MultiLineString, Point
from django.test import TestCase
from trails.models import Outing, Trail


class TrailSortingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        for i in range(32):
            geometry = MultiLineString(LineString((-2 + i * .001, 43), (-2 + i * .001, 43.001)), srid=4326)
            trail = Trail.objects.create(source_id=f'sort-{i}', name=f'Trail {i}', category='PR', geometry=geometry,
                                         track_ascent_m=None if i == 31 else (31 - i) * 10, source_url='https://example.com/')
            Outing.objects.create(trail=trail, name=trail.name, geometry=geometry, walking_start=Point(-2 + i * .001, 43, srid=4326),
                                  walking_length_m=(32 - i) * 100, return_plan='')

    def test_global_ordering_across_pages_and_missing_ascent_last(self):
        for field, key in [('proximity', 'route_distance_m'), ('distance', 'walking_distance_m'), ('ascent', 'ascent_m'), ('name', 'name')]:
            for order in ['asc', 'desc']:
                with self.subTest(field=field, order=order):
                    query = dict(lat=43, lon=-2, radius_km=5, sort=field, order=order)
                    pages = [self.client.get('/api/v1/outings/', {**query, 'page': page}).json() for page in [1, 2]]
                    records = pages[0]['results'] + pages[1]['results']
                    self.assertEqual(len(records), 32)
                    self.assertEqual(len({r['id'] for r in records}), 32)
                    values = [r[key] for r in records if r[key] is not None]
                    self.assertEqual(values, sorted(values, reverse=order == 'desc'))
                    if field == 'ascent': self.assertIsNone(records[-1][key])
                    self.assertEqual(pages[0]['next_page'], 2)
                    self.assertIsNone(pages[1]['next_page'])

    def test_default_proximity_and_invalid_sort(self):
        query = dict(lat=43, lon=-2, radius_km=5)
        default = self.client.get('/api/v1/outings/', query).json()
        explicit = self.client.get('/api/v1/outings/', {**query, 'sort': 'proximity', 'order': 'asc'}).json()
        self.assertEqual([r['id'] for r in default['results']], [r['id'] for r in explicit['results']])
        self.assertEqual(self.client.get('/api/v1/outings/', {**query, 'sort': 'invalid'}).status_code, 400)

    def test_name_search_ignores_radius_matches_titles_and_route_ids(self):
        outing = Outing.objects.select_related('trail').first()
        outing.name = 'Forest walk'
        outing.save(update_fields=['name'])
        outing.trail.name = 'Official woodland route'
        outing.trail.route_code = 'PR-BI 101'
        outing.trail.save(update_fields=['name', 'route_code'])
        query = dict(lat=0, lon=0, radius_km=1)
        self.assertEqual(self.client.get('/api/v1/outings/', query).json()['count'], 0)
        for term in ['forest', 'woodland', 'pr-bi-101', 'PR BI 0101', outing.trail.source_id]:
            with self.subTest(term=term):
                result = self.client.get('/api/v1/outings/', {**query, 'trail_query': term}).json()
                self.assertIn(outing.pk, [r['id'] for r in result['results']])
        self.assertEqual(self.client.get('/api/v1/outings/', {**query, 'trail_query': 'not a real trail'}).json()['count'], 0)
        for order in ['asc', 'desc']:
            pages = [self.client.get('/api/v1/outings/', {**query, 'trail_query': 'trail', 'sort': 'name', 'order': order, 'page': n}).json() for n in [1, 2]]
            names = [r['name'] for page in pages for r in page['results']]
            self.assertEqual(len(names), 31)
            self.assertEqual(names, sorted(names, key=str.lower, reverse=order == 'desc'))

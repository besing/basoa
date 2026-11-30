from unittest.mock import patch
from datetime import date
from django.contrib.gis.geos import LineString, MultiLineString, Point
from django.test import TransactionTestCase, SimpleTestCase
from django.test.utils import CaptureQueriesContext
from django.db import connection
from trails.models import Outing, Trail
from trails.api import cache


class ResponseCacheTests(TransactionTestCase):
    def setUp(self):
        cache._store.clear()
        cache._size = 0
        geometry = MultiLineString(LineString((-2, 43), (-2, 43.001)), srid=4326)
        trail = Trail.objects.create(source_id='cache-test', name='Before', category='PR',
            geometry=geometry, source_url='https://example.com/')
        self.outing = Outing.objects.create(trail=trail, name='Before', geometry=geometry,
            walking_start=Point(-2, 43, srid=4326), walking_length_m=1000, return_plan='')
        self.query = dict(lat=43, lon=-2, radius_km=5, include='map')

    def test_hit_reuses_json_but_database_commit_invalidates_it(self):
        first = self.client.get('/api/v1/outings/', self.query)
        self.assertEqual(first.status_code, 200)
        with self.assertNumQueries(1):
            second = self.client.get('/api/v1/outings/', self.query)
        self.assertEqual(second.content, first.content)
        self.assertEqual(second['Cache-Control'], 'private, no-store')
        Outing.objects.filter(pk=self.outing.pk).update(name='After')
        changed = self.client.get('/api/v1/outings/', self.query).json()
        self.assertEqual(changed['map_results'][0]['name'], 'After')
        self.assertEqual(changed['results'][0]['name'], 'After')

    def test_date_and_filters_invalidate_and_cookie_requests_bypass(self):
        self.client.get('/api/v1/outings/', self.query)
        with patch('trails.api.cache.timezone.localdate', return_value=date(2099, 1, 1)):
            with CaptureQueriesContext(connection) as queries:
                self.client.get('/api/v1/outings/', self.query)
            self.assertGreater(len(queries), 1)
        self.assertEqual(self.client.get('/api/v1/outings/', {**self.query, 'circular_only': 'true'}).json()['count'], 0)
        self.client.cookies['consent'] = 'yes'
        with CaptureQueriesContext(connection) as queries:
            self.client.get('/api/v1/outings/', self.query)
        self.assertGreater(len(queries), 1)


class CacheBudgetTests(SimpleTestCase):
    def setUp(self):
        cache._store.clear()
        cache._size = 0

    def test_byte_budget_eviction_and_expiry(self):
        with patch.object(cache, 'MAX_BYTES', 10), patch.object(cache, 'MAX_ENTRY_BYTES', 8):
            cache._put('a', b'123456', {})
            cache._put('b', b'123456', {})
            self.assertIsNone(cache._get('a'))
            self.assertEqual(cache._get('b')[0], b'123456')
            cache._put('oversized', b'123456789', {})
            self.assertIsNone(cache._get('oversized'))
            with patch('trails.api.cache.time.monotonic', return_value=float('inf')):
                self.assertIsNone(cache._get('b'))
            self.assertEqual(cache._size, 0)

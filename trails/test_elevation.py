from django.test import TestCase
from django.contrib.gis.geos import LineString, MultiLineString, Point
from trails.models import Trail, Outing


class ElevationProfileTests(TestCase):
    def setUp(self):
        self.geometry = MultiLineString(
            LineString([(-2.9,43.2),(-2.89,43.2)]),
            LineString([(-2.5,43.2),(-2.49,43.2)]), srid=4326)
        self.trail = Trail.objects.create(source_id='profile', name='Profile', category='PR',
            geometry=self.geometry, source_url='https://example.com/',
            track_point_elevations_m=[[100,150],[200,180]], track_ascent_m=50, track_descent_m=20)
        self.outing = Outing.objects.create(trail=self.trail,name='Profile',geometry=self.geometry,
            walking_start=Point(-2.9,43.2,srid=4326),walking_length_m=1600,return_plan='Full track')

    def test_profile_preserves_sections_coordinates_and_does_not_measure_gap(self):
        response=self.client.get(f'/api/v1/outings/{self.outing.pk}/elevation/')
        self.assertEqual(response.status_code,200)
        data=response.json()
        self.assertEqual(data['status'],'available')
        self.assertEqual(len(data['segments']),2)
        self.assertEqual(data['segments'][0][-1]['distance_m'],data['segments'][1][0]['distance_m'])
        self.assertLess(data['distance_m'],2000)
        self.assertGreater(data['distance_m'],1000)
        self.assertEqual(data['segments'][1][0]['longitude'],-2.5)
        self.assertEqual(data['segments'][1][0]['elevation_m'],200)

    def test_missing_or_mismatched_profile_stays_unavailable(self):
        for profile in ([], [[100]], [[100,None],[200,180]]):
            self.trail.track_point_elevations_m=profile;self.trail.save()
            data=self.client.get(f'/api/v1/outings/{self.outing.pk}/elevation/').json()
            self.assertEqual(data['status'],'unavailable')
            self.assertEqual(data['segments'],[])

    def test_summary_supplies_popup_facts_without_loading_elevation_profile(self):
        data=self.client.get('/api/v1/outings/',{'lat':43.2,'lon':-2.9,'radius_km':5}).json()
        row=data['results'][0]
        self.assertEqual(row['category'],'PR')
        self.assertEqual((row['ascent_m'],row['descent_m']),(50,20))
        self.assertNotIn('segments',row)
        self.assertEqual(self.client.get('/api/v1/outings/999999/elevation/').status_code,404)

    def test_placeholder_heights_are_unavailable_in_profile_detail_and_search(self):
        self.trail.track_point_elevations_m = [[.000098, .000098], [.000098, .000098]]
        self.trail.track_ascent_m = self.trail.track_descent_m = 0
        self.trail.track_elevation_min_m = self.trail.track_elevation_max_m = 0
        self.trail.save()
        self.assertEqual(self.client.get(f'/api/v1/outings/{self.outing.pk}/elevation/').json()['status'], 'unavailable')
        detail = self.client.get(f'/api/v1/outings/{self.outing.pk}/').json()
        self.assertIsNone(detail['elevation']['ascent'])
        self.assertIsNone(detail['elevation']['high'])
        row = self.client.get('/api/v1/outings/', {'lat': 43.2, 'lon': -2.9}).json()['results'][0]
        self.assertIsNone(row['ascent_m'])
        self.assertIsNone(row['descent_m'])

    def test_flat_nonzero_elevation_and_individual_zero_samples_are_valid(self):
        from trails.management.commands.import_fedme import point_elevations
        self.assertEqual(point_elevations([[(-2, 43, .000098), (-2, 43.01, .000098)]]), [])
        self.assertEqual(point_elevations([[(-2, 43, 0), (-2, 43.01, 10)]]), [[0, 10]])
        self.trail.track_point_elevations_m = [[100, 100], [100, 100]]
        self.trail.track_ascent_m = self.trail.track_descent_m = 0
        self.trail.track_elevation_min_m = self.trail.track_elevation_max_m = 100
        self.trail.save()
        self.assertEqual(self.client.get(f'/api/v1/outings/{self.outing.pk}/elevation/').json()['status'], 'available')
        self.assertEqual(self.client.get(f'/api/v1/outings/{self.outing.pk}/').json()['elevation']['ascent'], 0)

    def test_metadata_uses_ordered_track_comparison_without_loading_geometry(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        from trails.api.views import detail_outings

        reversed_geometry = MultiLineString(
            LineString([(-2.89, 43.2), (-2.9, 43.2)]),
            LineString([(-2.5, 43.2), (-2.49, 43.2)]), srid=4326,
        )
        self.outing.geometry = reversed_geometry
        self.outing.ascent_m = 123
        self.outing.save()

        record = detail_outings().get(pk=self.outing.pk)
        self.assertFalse(record.geometry_matches_trail)
        self.assertIn("geometry", record.get_deferred_fields())
        self.assertIn("geometry", record.trail.get_deferred_fields())
        self.assertIn("track_point_elevations_m", record.trail.get_deferred_fields())

        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(f"/api/v1/outings/{self.outing.pk}/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["elevation"]["ascent"], 123)
        selects = [query["sql"] for query in queries if query["sql"].startswith("SELECT")]
        self.assertEqual(len(selects), 3)  # Detail, equivalent sources, access notices.
        self.assertTrue(all('"trails_province"."boundary"' not in sql for sql in selects))
        self.assertEqual(self.client.get(f"/api/v1/outings/{self.outing.pk}/elevation/").json()["status"], "unavailable")

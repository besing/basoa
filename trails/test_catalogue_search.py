from io import StringIO
from unittest.mock import patch
from django.test import TestCase
from django.contrib.gis.geos import LineString, MultiLineString, MultiPolygon, Polygon, Point
from django.core.management import call_command
from .models import Trail, Outing, Province


class CatalogueSearchTests(TestCase):
    def trail(self, name, lines, **extra):
        return Trail.objects.create(source_id=name, name=name, category='GR', geometry=MultiLineString(*[LineString(line) for line in lines], srid=4326), source_url='https://example.com/', **extra)

    def sync(self):
        call_command('sync_catalogue_outings', stdout=StringIO())

    def test_nationwide_search_includes_island_trails_without_an_origin(self):
        self.trail("Zaragoza", [[(-1, 41), (-1.1, 41)]])
        self.trail("Anaga", [[(-16, 28), (-16.1, 28)]])
        self.sync()

        response = self.client.get('/api/v1/outings/', {'nationwide': 'true', 'include': 'map'})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual([row['name'] for row in data['results']], ['Anaga', 'Zaragoza'])
        self.assertEqual(data['parameters']['sort'], 'name')
        self.assertTrue(all(row['route_distance_m'] is None for row in data['results']))
        self.assertEqual({row['id'] for row in data['results']},
                         {row['id'] for row in data['map_results']})

    def test_full_geometry_crosses_circle_without_any_vertex_inside(self):
        track = self.trail('crossing', [[(-3,43),(-1,43)]], published_length_m=300000)
        outside = self.trail('outside', [[(-3,44),(-1,44)]])
        self.sync()
        data = self.client.get('/api/v1/outings/', {'lat':43,'lon':-2,'radius_km':5}).json()
        self.assertEqual([r['name'] for r in data['results']], ['crossing'])
        row = data['results'][0]
        self.assertLess(row['route_distance_m'], 1000)
        self.assertGreater(row['origin_distance_m'],5000)
        self.assertIn('Elevation unavailable',row['quality_flags'])
        original = list(Outing.objects.values_list('id',flat=True));self.sync()
        self.assertEqual(list(Outing.objects.values_list('id',flat=True)),original)
        self.assertEqual(Outing.objects.count(),2)

    def test_nationwide_overview_keeps_short_multipart_tracks(self):
        sections = [[(-2, 43), (-1.9999, 43)], [(-1.9998, 43), (-1.9997, 43)]]
        self.trail("Short multipart trail", sections)
        self.sync()

        response = self.client.get('/api/v1/outings/', {'nationwide': 'true', 'include': 'map'})

        self.assertEqual(response.status_code, 200)
        geometry = response.json()['map_results'][0]['geometry']
        self.assertEqual(geometry['type'], 'MultiLineString')
        self.assertEqual(geometry['coordinates'], [[list(point) for point in line] for line in sections])

    def test_local_map_detail_preserves_bends_and_selects_crossing_tracks(self):
        points = [(-2.2, 43), (-2.0, 43.001), (-1.8, 43)]
        crossing = self.trail("Crossing detail", [points])
        self.trail("Outside detail", [[(-2.2, 44), (-1.8, 44)]])
        self.sync()

        response = self.client.get('/api/v1/map-tracks/', {'bounds': '-2.1,42.9,-1.9,43.1'})
        self.assertEqual(response.status_code, 200)
        tracks = response.json()['tracks']
        outing_id = str(Outing.objects.get(trail=crossing).pk)
        self.assertEqual(list(tracks), [outing_id])
        self.assertEqual(tracks[outing_id]['coordinates'], [[list(point) for point in points]])

    def test_local_map_detail_rejects_an_unbounded_request(self):
        response = self.client.get('/api/v1/map-tracks/', {'bounds': '-10,35,5,45'})
        self.assertEqual(response.status_code, 400)

    def test_multipart_does_not_join_gaps_and_circular_filter_is_optional(self):
        self.trail('gap',[[(-3,43),(-2.5,43)],[(-1.5,43),(-1,43)]])
        self.trail('one-section-near',[[(-2,43),(-1.99,43)],[(-1,44),(-.99,44)]])
        self.trail('circle',[[(-2,43),(-1.99,43),(-2,43)]])
        self.sync()
        params={'lat':43,'lon':-2,'radius_km':5}
        self.assertEqual(self.client.get('/api/v1/outings/',params).json()['count'],2)
        rows=self.client.get('/api/v1/outings/',{**params,'circular_only':'true'}).json()['results']
        self.assertEqual([r['name'] for r in rows],['circle'])

    def test_location_normalization_and_gps_preserve_measured_origin(self):
        Province.objects.create(code='48',name='Bizkaia',community_code='16',community='País Vasco',boundary=MultiPolygon(Polygon(((-4,42),(-1,42),(-1,45),(-4,45),(-4,42))),srid=4326))
        result={'place_id':'example', 'city':'Bilbao','country_code':'es','lat':43.263,'lon':-2.935}
        with patch('trails.api.locations.provider',return_value=[result]):
            data=self.client.get('/api/v1/locations/',{'q':'bil'}).json()
            self.assertEqual(len(data['results']),1)
            self.assertEqual(data['results'][0]['label'], 'Bilbao · Bizkaia')
            response=self.client.post('/api/v1/locations/reverse/',data={'latitude':43.25,'longitude':-2.94},content_type='application/json')
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.json()['latitude'],43.25)
            self.assertEqual(response.json()['longitude'],-2.94)
        from django.test import Client
        self.assertEqual(Client(enforce_csrf_checks=True).post('/api/v1/locations/reverse/',data={'latitude':43.25,'longitude':-2.94},content_type='application/json').status_code,403)
        self.assertEqual(self.client.post('/api/v1/locations/reverse/',data={'latitude':0,'longitude':0},content_type='application/json').status_code,400)

    def test_map_includes_all_matches_while_list_stays_paginated(self):
        for i in range(30):
            self.trail(f'route-{i}', [[(-2,43),(-1.99,43)]])
        self.sync()
        query={'lat':43,'lon':-2,'radius_km':5,'include':'map'}
        data=self.client.get('/api/v1/outings/',query).json()
        self.assertEqual(data['count'],30)
        self.assertEqual(len(data['results']),25)
        self.assertEqual(len(data['map_results']),30)
        self.assertNotIn('geometry',data['results'][0])
        self.assertTrue(all(row['geometry']['type']=='MultiLineString' for row in data['map_results']))
        next_page=self.client.get('/api/v1/outings/',{**query,'page':2}).json()
        self.assertEqual(len(next_page['results']),5)
        self.assertEqual([r['id'] for r in next_page['map_results']],[r['id'] for r in data['map_results']])

    def test_equivalent_source_is_searchable_with_both_names_and_networks(self):
        track = self.trail('Primary stage', [[(-2, 43), (-1.99, 43)]], route_code='GR 99')
        Trail.objects.create(
            source_id='VV:test', name='Alternate railway name', category='VV',
            geometry=track.geometry, equivalent_to=track,
            source_url='https://example.com/greenway', attribution='Greenway publisher',
        )
        self.sync()
        outing = Outing.objects.get(trail=track)
        self.assertEqual(Outing.objects.count(), 1)
        for query in ('Via Verde', 'Vía Verde', 'Alternate railway', 'GR 99'):
            with self.subTest(query=query):
                data = self.client.get('/api/v1/outings/', {
                    'lat': 43, 'lon': -2, 'radius_km': 5, 'trail_query': query, 'include': 'map',
                }).json()
                self.assertEqual(data['count'], 1)
                for row in (data['results'][0], data['map_results'][0]):
                    self.assertEqual(row['id'], outing.pk)
                    self.assertEqual(row['name'], 'Primary stage · Alternate railway name')
                    self.assertEqual(row['category'], 'GR')
                    self.assertEqual(row['networks'], ['VV'])
        detail = self.client.get(f'/api/v1/outings/{outing.pk}/').json()
        self.assertEqual(detail['additional_sources'][0]['attribution'], 'Greenway publisher')

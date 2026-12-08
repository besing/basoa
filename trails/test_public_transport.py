import tempfile
import zipfile
from pathlib import Path
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase


class TransportArchiveValidationTests(SimpleTestCase):
    def setUp(self):
        self.catalogue = patch("trails.management.commands.import_public_transport.Outing.objects")
        mocked = self.catalogue.start()
        mocked.select_related.return_value.all.return_value = []
        self.addCleanup(self.catalogue.stop)
    def test_invalid_archive_preserves_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / 'bad.zip'
            archive.write_text('not a zip')
            with self.assertRaises(CommandError):
                call_command('import_public_transport', str(archive))

    def test_invalid_coordinates_rejected_before_database_access(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / 'bad.zip'
            with zipfile.ZipFile(archive, 'w') as output:
                output.writestr('stops.txt', 'stop_id,stop_name,stop_lat,stop_lon\n1,Stop,nan,0\n')
            with self.assertRaisesMessage(CommandError, 'No valid feeds'):
                call_command('import_public_transport', str(archive))

    def test_empty_passenger_stop_set_does_not_clear_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / 'empty.zip'
            with zipfile.ZipFile(archive, 'w') as output:
                output.writestr('stops.txt', 'stop_id,stop_name,stop_lat,stop_lon,location_type\n1,Entrance,43,-2,2\n')
            with self.assertRaisesMessage(CommandError, 'No valid feeds'):
                call_command('import_public_transport', str(archive))

from datetime import date, timedelta
from io import StringIO
from unittest.mock import patch
from django.contrib.gis.geos import LineString, MultiLineString, Point
from django.test import TestCase
from trails.models import Trail, Outing, TransportCatalogue
from trails.transport.gtfs import GTFS, qualifies, date_ranges
from trails.transport.snapshot import finalize, geometry_hash, publish, read_snapshot, summary
from trails.transport.nap import NAPClient


def write_feed(path, exception='1', pickup='0', dropoff='0', time='08:00:00'):
    files = {
        'stops.txt': 'stop_id,stop_name,stop_lat,stop_lon\nS,Midway,43,-2\nDEAD,Abandoned,43,-2.001\n',
        'agency.txt': 'agency_id,agency_name,agency_timezone\nA,Regional Bus,Europe/Madrid\n',
        'routes.txt': 'route_id,agency_id,route_type,route_short_name\nR,A,3,B1\n',
        'trips.txt': 'route_id,service_id,trip_id\nR,C,T\n',
        'calendar_dates.txt': f'service_id,date,exception_type\nC,20261129,{exception}\n',
        'stop_times.txt': f'trip_id,stop_id,stop_sequence,arrival_time,departure_time,pickup_type,drop_off_type\nT,S,1,{time},{time},{pickup},{dropoff}\n',
        'frequencies.txt': '',
    }
    with zipfile.ZipFile(path, 'w') as output:
        for name, body in files.items(): output.writestr(name, body)


class ServiceEvidenceTests(SimpleTestCase):
    def test_exact_28_day_boundaries_and_gaps(self):
        today = date(2026, 11, 29)
        for offset in (-28, 28):
            self.assertTrue(qualifies(date_ranges([today + timedelta(days=offset)]), today))
        for offset in (-29, 29):
            self.assertFalse(qualifies(date_ranges([today + timedelta(days=offset)]), today))
        self.assertFalse(qualifies(date_ranges([today - timedelta(days=40), today + timedelta(days=40)]), today))

    def test_exception_only_feed_and_dead_stop(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'feed.zip'; write_feed(path)
            reader = GTFS(path)
            try:
                evidence = reader.services(set(reader.stops()), date(2026, 11, 29))
                self.assertEqual(evidence['S'][0]['dates'], [['2026-11-29', '2026-11-29']])
                self.assertNotIn('DEAD', evidence)
                self.assertEqual(evidence['S'][0]['mode'], 'bus')
            finally: reader.close()

    def test_no_boarding_or_alighting_is_excluded_and_after_midnight_is_shifted(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'feed.zip'
            write_feed(path, pickup='1', dropoff='1')
            reader = GTFS(path)
            try: self.assertFalse(reader.services({'S'}, date(2026, 11, 29)))
            finally: reader.close()
            write_feed(path, time='25:30:00', pickup='2')
            reader = GTFS(path)
            try:
                service = reader.services({'S'}, date(2026, 11, 29))['S'][0]
                self.assertEqual(service['dates'], [['2026-11-30', '2026-11-30']])
                self.assertTrue(service['booking_required'])
            finally: reader.close()

    def test_weekly_calendar_removal_and_extra_day(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'feed.zip'; write_feed(path, exception='2')
            with zipfile.ZipFile(path, 'a') as output:
                output.writestr('calendar.txt', 'service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\nC,1,1,1,1,1,1,1,20261101,20261231\n')
            reader = GTFS(path)
            try:
                dates = reader.services({'S'}, date(2026, 11, 29))['S'][0]['dates']
                self.assertFalse(any(start <= '2026-11-29' <= end for start, end in dates))
                self.assertTrue(any(start <= '2026-11-30' <= end for start, end in dates))
            finally: reader.close()

    def test_summary_ages_out_and_does_not_require_a_refresh_job(self):
        day = date(2026, 11, 29)
        stop = dict(feed_id='test:1', distance_m=400, trailhead_distance_m=2000,
                    services=[dict(mode='train', operator='Test', booking_required=False,
                                   dates=[['2026-11-29', '2026-11-29']])])
        payload = finalize([stop], day, verified=True, geometry='test', feeds=[], checked_at='2026-11-29')
        self.assertEqual(summary(payload, reference=day + timedelta(days=28))['stop_count'], 1)
        self.assertEqual(summary(payload, reference=day + timedelta(days=29))['stop_count'], 0)
        self.assertIn('2026-12-27', payload['qualification_dates'])
        self.assertNotIn('2026-12-28', payload['qualification_dates'])

    def test_expired_feed_validity_overrides_long_running_calendars(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'feed.zip'; write_feed(path)
            with zipfile.ZipFile(path, 'a') as output:
                output.writestr('feed_info.txt', 'feed_start_date,feed_end_date\n20250101,20261001\n')
            reader = GTFS(path)
            try: self.assertEqual(reader.services({'S'}, date(2026, 11, 29)), {})
            finally: reader.close()

    def test_catalogue_status_reports_expired_snapshot(self):
        from trails.transport.presentation import catalogue_status
        with patch('trails.transport.presentation.TransportCatalogue.objects') as manager:
            manager.filter.return_value.values_list.return_value.first.return_value = {
                'created_at': '2025-01-01T00:00:00Z', 'feeds': [], 'service_verification': 'scheduled'}
            self.assertEqual(catalogue_status()['status'], 'outdated')

    def test_nap_merges_datasets_split_across_resource_pages(self):
        client = NAPClient('EXAMPLE')
        with patch.object(client, 'get', side_effect=[
            [{'id': 1, 'ficheros': [{'id': 2}]}],
            [{'id': 1, 'ficheros': [{'id': 3}]}, {'id': 4, 'ficheros': []}], []]):
            rows = list(client.datasets())
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]['ficheros'], [{'id': 2}, {'id': 3}])
        self.assertEqual(client.key, 'example')


class TransportIntegrationTests(TestCase):
    def setUp(self):
        self.geometry = MultiLineString(LineString((-2.02, 43), (-1.98, 43)), srid=4326)
        trail = Trail.objects.create(source_id='transport-test', name='Transport', category='PR', geometry=self.geometry,
                                     source_url='https://example.com/')
        self.outing = Outing.objects.create(trail=trail, name='Transport', geometry=self.geometry,
            walking_start=Point(-2.02, 43, srid=4326), walking_length_m=3300, return_plan='')

    def test_import_matches_midsegment_export_load_and_stale_geometry(self):
        with tempfile.TemporaryDirectory() as directory:
            path, snapshot = Path(directory) / 'feed.zip', Path(directory) / 'snapshot.json'
            write_feed(path)
            call_command('import_public_transport', str(path), reference_date=date(2026, 11, 29), output=snapshot, stdout=StringIO())
            self.outing.refresh_from_db(); self.assertFalse(self.outing.public_transport)
            call_command('load_public_transport', str(snapshot), stdout=StringIO())
            self.outing.refresh_from_db()
            self.assertEqual(len(self.outing.public_transport['stops']), 1)
            with patch('trails.transport.presentation.timezone.localdate', return_value=date(2026, 11, 29)), patch('trails.transport.snapshot.timezone.localdate', return_value=date(2026, 11, 29)):
                query = {'lat': 43, 'lon': -2, 'radius_km': 5, 'public_transport_only': 'true', 'include': 'map'}
                data = self.client.get('/api/v1/outings/', query).json()
                self.assertEqual(data['count'], 1)
                self.assertEqual(len(data['map_results']), 1)
                self.assertEqual(data['results'][0]['public_transport']['modes'], ['bus'])
                self.assertFalse(data['results'][0]['public_transport']['near_trailhead'])
                self.assertNotIn('stops', data['results'][0]['public_transport'])
                detail = self.client.get(f'/api/v1/outings/{self.outing.pk}/').json()
                self.assertEqual(detail['public_transport']['stop_count'], 1)
                self.outing.geometry = MultiLineString(LineString((-2.03, 43), (-1.98, 43)), srid=4326)
                self.outing.save(update_fields=['geometry'])
                self.assertEqual(self.client.get('/api/v1/outings/', query).json()['count'], 0)
                with self.assertRaises(CommandError): call_command('load_public_transport', str(snapshot), stdout=StringIO())

    def test_invalid_feed_does_not_replace_existing_snapshot(self):
        self.outing.public_transport = {'sentinel': True}; self.outing.save()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'feed.zip'; write_feed(path)
            bad = Path(directory) / 'bad.zip'; bad.write_text('invalid')
            with self.assertRaises(CommandError):
                call_command('import_public_transport', str(path), str(bad), reference_date=date(2026, 11, 29), stdout=StringIO())
        self.outing.refresh_from_db(); self.assertEqual(self.outing.public_transport, {'sentinel': True})

    def test_missing_only_snapshot_leaves_previously_checked_outings_and_metadata_intact(self):
        trail = Trail.objects.create(
            source_id='previously-checked', name='Previously checked', category='PR',
            geometry=self.geometry, source_url='https://example.com/',
        )
        previous = {'stop_count': 0, 'geometry_hash': geometry_hash(self.geometry)}
        checked = Outing.objects.create(
            trail=trail, name=trail.name, geometry=self.geometry,
            walking_start=self.outing.walking_start, walking_length_m=3300,
            public_transport=previous,
        )
        metadata = {'created_at': '2026-11-28T00:00:00+00:00'}
        TransportCatalogue.objects.create(pk='active', metadata=metadata)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'feed.zip'
            snapshot = Path(directory) / 'increment.json'
            write_feed(path)
            call_command(
                'import_public_transport', str(path), missing_only=True,
                reference_date=date(2026, 11, 29), output=snapshot,
                cache_directory=Path(directory) / 'cache', stdout=StringIO(),
            )
            self.assertEqual(list(read_snapshot(snapshot)['outings']), [self.outing.trail.source_id])
            call_command('load_public_transport', str(snapshot), stdout=StringIO())
            self.outing.refresh_from_db()
            self.assertEqual(self.outing.public_transport['stop_count'], 1)
            # A second load must preserve a transport result published after the export.
            self.outing.public_transport = previous
            self.outing.save(update_fields=['public_transport'])
            call_command('load_public_transport', str(snapshot), stdout=StringIO())
        self.outing.refresh_from_db()
        checked.refresh_from_db()
        self.assertEqual(self.outing.public_transport, previous)
        self.assertEqual(checked.public_transport, previous)
        self.assertEqual(TransportCatalogue.objects.get(pk='active').metadata, metadata)

    def test_overlay_includes_all_matching_outings_and_groups_colocated_records(self):
        with tempfile.TemporaryDirectory() as directory:
            first, second = Path(directory) / 'a.zip', Path(directory) / 'b.zip'
            write_feed(first); write_feed(second)
            for index in range(30):
                trail = Trail.objects.create(source_id=f'overlay-{index}', name=f'Overlay {index}', category='PR', geometry=self.geometry,
                                             source_url='https://example.com/')
                Outing.objects.create(trail=trail, name=trail.name, geometry=self.geometry,
                    walking_start=Point(-2.02, 43, srid=4326), walking_length_m=3300, return_plan='')
            self.outing.route_shape = 'circular'; self.outing.save(update_fields=['route_shape'])
            call_command('import_public_transport', str(first), str(second), reference_date=date(2026, 11, 29), stdout=StringIO())
            with patch('trails.transport.presentation.timezone.localdate', return_value=date(2026, 11, 29)), patch('trails.transport.snapshot.timezone.localdate', return_value=date(2026, 11, 29)):
                query = dict(lat=43, lon=-2, radius_km=5, public_transport_only='true')
                with self.assertNumQueries(2):
                    response = self.client.get('/api/v1/transport-stops/', query)
                self.assertEqual(response.status_code, 200)
                features = response.json()['features']
                self.assertEqual(len(features), 1)
                properties = features[0]['properties']
                self.assertEqual(len(properties['outing_ids']), 31)
                self.assertNotIn('members', properties)
                self.assertNotIn('websites', properties)
                self.assertTrue(all(key in response.json()['websites'] for key in properties['website_ids']))
                self.assertEqual(properties['icon'], 'bus')
                self.assertEqual(properties['service_verification'], 'scheduled')
                self.assertEqual(len(self.client.get('/api/v1/transport-stops/', {**query, 'circular_only': 'true'}).json()['features'][0]['properties']['outing_ids']), 1)
                self.assertEqual(self.client.get('/api/v1/transport-stops/', {**query, 'lat': 0}).json()['features'], [])
                self.assertEqual(self.client.get('/api/v1/transport-stops/', {'lat': 'nan', 'lon': -2}).status_code, 400)


class TransportWebsiteTests(SimpleTestCase):
    def test_links_prefer_stop_then_route_then_operator(self):
        from trails.transport.websites import stop_websites, overview_websites, safe_url
        service = dict(operator='Regional Bus', website_url='https://bus.example/line/1', operator_url='https://bus.example/')
        self.assertEqual(stop_websites({'website_url': 'https://bus.example/stop/1'}, [service])[0]['url'], 'https://bus.example/stop/1')
        self.assertEqual(stop_websites({}, [service])[0]['url'], service['website_url'])
        self.assertEqual(stop_websites({}, [{**service, 'website_url': 'javascript:alert(1)'}])[0]['url'], service['operator_url'])
        stops = [{'websites': stop_websites({}, [service])}, {'websites': stop_websites({}, [{**service, 'website_url': 'https://bus.example/line/2'}])}]
        self.assertEqual(overview_websites(stops), [dict(url='https://bus.example/', operator='Regional Bus')])
        for value in ['javascript:alert(1)', '//bus.example', 'https://user:secret@bus.example', 'https://[invalid']:
            self.assertEqual(safe_url(value), '')

    def test_gtfs_retains_optional_urls_and_active_summary_only(self):
        from trails.transport.websites import stop_websites
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'feed.zip'
            write_feed(path)
            with zipfile.ZipFile(path) as archive:
                files = {name: archive.read(name).decode() for name in archive.namelist()}
            files['agency.txt'] = 'agency_id,agency_name,agency_timezone,agency_url\nA,Regional Bus,Europe/Madrid,https://bus.example/\n'
            files['routes.txt'] = 'route_id,agency_id,route_type,route_url\nR,A,3,https://bus.example/line/1\n'
            files['stops.txt'] = 'stop_id,stop_name,stop_lat,stop_lon,stop_url\nS,Midway,43,-2,https://bus.example/stop/1\n'
            with zipfile.ZipFile(path, 'w') as archive:
                for name, content in files.items(): archive.writestr(name, content)
            reader = GTFS(path)
            try:
                service = reader.services({'S'}, date(2026, 11, 29))['S'][0]
                self.assertEqual(service['website_url'], 'https://bus.example/line/1')
                self.assertEqual(service['operator_url'], 'https://bus.example/')
                self.assertEqual(stop_websites(reader.stops()['S'], [service])[0]['url'], 'https://bus.example/stop/1')
                stop = dict(reader.stops()['S'], services=[service], distance_m=20, trailhead_distance_m=40)
                payload = dict(stops=[stop], evidence_until='2026-12-27')
                self.assertEqual(len(summary(payload, date(2026, 11, 29))['websites']), 1)
                self.assertEqual(summary(payload, date(2027, 2, 1))['websites'], [])
            finally:
                reader.close()

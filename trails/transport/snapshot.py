"""Local spatial enrichment, portable snapshots and atomic publication."""
import hashlib
import json
from datetime import date, timedelta
from pathlib import Path

from django.db import connection, transaction
from django.utils import timezone
from trails.models import Outing, TransportCatalogue
from .gtfs import qualifies, range_days

from .websites import stop_websites, overview_websites

VERSION = 2


def geometry_hash(geometry):
    return hashlib.md5(bytes(geometry.ewkb), usedforsecurity=False).hexdigest()


def spatial_matches(stops, outing_ids=None):
    if not stops: return []
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute('CREATE TEMP TABLE pt_import_stops (stop_id text PRIMARY KEY, point geography(Point,4326)) ON COMMIT DROP')
        with cursor.cursor.copy('COPY pt_import_stops (stop_id,point) FROM STDIN') as copy:
            for stop in stops.values():
                copy.write_row((stop['stop_id'], f"SRID=4326;POINT({stop['longitude']} {stop['latitude']})"))
        cursor.execute('CREATE INDEX ON pt_import_stops USING gist(point)')
        cursor.execute('ANALYZE pt_import_stops')
        query = '''SELECT o.id, s.stop_id, ST_Distance(o.geometry::geography,s.point),
            ST_Distance(o.walking_start,s.point),
            ST_X(ST_ClosestPoint(o.geometry,s.point::geometry)),
            ST_Y(ST_ClosestPoint(o.geometry,s.point::geometry)),
            md5(ST_AsEWKB(o.geometry))
            FROM trails_outing o JOIN pt_import_stops s
            ON ST_DWithin(o.geometry::geography,s.point,1000)'''
        if outing_ids is None:
            cursor.execute(query)
        else:
            cursor.execute(query + ' WHERE o.id = ANY(%s)', [outing_ids])
        rows = cursor.fetchall()
        cursor.execute("DROP TABLE pt_import_stops")
        return rows


def summary(payload, reference=None, detail=False):
    reference = reference or timezone.localdate()
    if not payload:
        return dict(status='not_loaded', service_verification='unknown', stop_count=0, modes=[], checked_at=None)
    unverified = payload.get('service_verification') == 'unverified'
    stops = []
    modes = set()
    mode_stops = {}
    for stop in payload.get('stops', []):
        services = [s for s in stop.get('services', []) if qualifies(s['dates'], reference)]
        if unverified or services:
            item = {k: v for k, v in stop.items() if k != 'services'}
            item['modes'] = sorted({s['mode'] for s in services})
            item['operators'] = sorted({s['operator'] for s in services})
            item['websites'] = stop_websites(stop, services)
            item['booking_required'] = any(s.get('booking_required') for s in services)
            if detail:
                for mode in item['modes']:
                    links = stop_websites(stop, [s for s in services if s['mode'] == mode])
                    mode_stops.setdefault(mode, []).append({'websites': links})
            modes.update(item['modes'])
            stops.append(item)
    status = 'nearby_unverified' if unverified and stops else 'confirmed' if stops else 'no_service_found'
    if not unverified and not stops and reference.isoformat() > payload.get('evidence_until', ''):
        status = 'outdated'
    result = dict(status=status, service_verification='unverified' if unverified else 'scheduled',
                  stop_count=len(stops), modes=sorted(modes), checked_at=payload.get('checked_at'),
                  nearest_distance_m=min((x['distance_m'] for x in stops), default=None),
                  near_trailhead=any(x['trailhead_distance_m'] <= 1000 for x in stops),
                  attribution='NAP · Ministerio de Transportes y Movilidad Sostenible',
                  source_url='https://nap.transportes.gob.es/',
                  coverage_partial=payload.get('coverage_partial', False))
    result['websites'] = overview_websites(stops)
    if detail:
        result['stops'] = stops
        result['mode_websites'] = {mode: overview_websites(items) for mode, items in mode_stops.items()}
    return result


def finalize(stops, reference, *, verified, geometry, feeds, checked_at, partial=False):
    intervals = []
    for stop in stops:
        for service in stop.get('services', []):
            for start, end in service['dates']:
                intervals.append((max(reference - timedelta(days=1), date.fromisoformat(start) - timedelta(days=28)),
                                  date.fromisoformat(end) + timedelta(days=28)))
    merged = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1] + timedelta(days=1):
            merged[-1][1] = max(end, merged[-1][1])
        elif start <= end:
            merged.append([start, end])
    qualification_dates = set()
    for start, end in merged:
        while start <= end:
            qualification_dates.add(start.isoformat())
            start += timedelta(days=1)
    return dict(version=VERSION, geometry_hash=geometry, checked_at=checked_at, feeds=sorted({stop['feed_id'] for stop in stops}),
                service_verification='scheduled' if verified else 'unverified',
                qualification_dates=sorted(qualification_dates), stop_count=len(stops), stops=stops,
                coverage_partial=partial, evidence_until=(reference + timedelta(days=28)).isoformat())


def publish(records, dry_run=False, metadata=None, *, missing_only=False):
    """Validate all trail identities/geometry before any updates, then activate atomically."""
    with transaction.atomic():
        candidates = Outing.objects.select_related('trail').filter(trail__source_id__in=records).order_by('pk')
        current = {o.trail.source_id: o for o in candidates.only(
            'pk', 'geometry', 'public_transport', 'trail__source_id'
        ).select_for_update(of=('self',))}
        updates = []
        for source_id, payload in records.items():
            outing = current.get(source_id)
            if not outing or geometry_hash(outing.geometry) != payload.get('geometry_hash'):
                raise ValueError(f'Trail geometry or identity changed: {source_id}; rebuild the snapshot.')
            if missing_only and outing.public_transport:
                continue
            outing.public_transport = payload
            updates.append(outing)
        if not dry_run:
            Outing.objects.bulk_update(updates, ['public_transport'], batch_size=50)
            if metadata is not None:
                TransportCatalogue.objects.update_or_create(pk='active', defaults={'metadata': metadata})
    return len(updates)


def read_snapshot(path):
    if Path(path).stat().st_size > 250_000_000:
        raise ValueError('Snapshot exceeds the 250 MB limit')
    value = json.loads(Path(path).read_text())
    if value.get('version') != VERSION or not isinstance(value.get('outings'), dict):
        raise ValueError('Unsupported transport snapshot')
    for key, payload in value['outings'].items():
        if not isinstance(key, str) or payload.get('version') != VERSION or not isinstance(payload.get('stops'), list):
            raise ValueError('Invalid outing snapshot')
        for stop in payload['stops']:
            if not -90 <= stop['latitude'] <= 90 or not -180 <= stop['longitude'] <= 180 or not 0 <= stop['distance_m'] <= 1000:
                raise ValueError('Invalid snapshot stop coordinates/distance')
    return value

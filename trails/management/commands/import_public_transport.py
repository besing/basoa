"""Manually build transport evidence from local GTFS feeds, then publish or export."""
import hashlib
import json
import zipfile
from collections import defaultdict
from datetime import date
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from trails.models import Outing
from trails.transport.gtfs import GTFS
from trails.transport.snapshot import VERSION, finalize, geometry_hash, publish, spatial_matches


class Command(BaseCommand):
    help = 'Build a transport snapshot locally from NAP GTFS; verifies scheduled service by default.'

    def add_arguments(self, parser):
        parser.add_argument('archives', nargs='*', type=Path)
        parser.add_argument('--manifest', type=Path)
        parser.add_argument('--output', type=Path, help='Export without modifying outing records')
        parser.add_argument('--dry-run', action='store_true')
        parser.add_argument('--missing-only', action='store_true', help='Build and publish results only for outings without a prior transport check')
        parser.add_argument('--allow-partial', action='store_true', help='Publish valid feeds while explicitly reporting invalid feeds; retain last-good matched evidence where available')
        parser.add_argument('--cache-directory', type=Path, default=Path('.local/transport/build-cache'))
        parser.add_argument('--unverified', action='store_true', help='Explicit stop-only fallback; no timetable verification')
        parser.add_argument('--reference-date', type=date.fromisoformat)
        parser.add_argument('--source', default='es-nap')
        parser.add_argument('--country', default='ES')

    def handle(self, *args, **options):
        reference = options['reference_date'] or timezone.localdate()
        checked = timezone.now().isoformat()
        feeds = []
        partial = False
        try:
            if options['manifest']:
                if options['archives']: raise ValueError('Choose a manifest or archives, not both.')
                manifest = json.loads(options['manifest'].read_text())
                if not manifest.get('complete'): raise ValueError('Incomplete NAP download manifest; rerun fetch before publishing.')
                partial = bool(manifest.get('targeted'))
                for feed in manifest['feeds']:
                    path = options['manifest'].parent / feed['path']
                    if path.resolve().parent != options['manifest'].parent.resolve(): raise ValueError('Unsafe manifest path')
                    feeds.append((path, feed))
            else:
                if len({p.name for p in options['archives']}) != len(options['archives']):
                    raise ValueError('Archive filenames must be unique to preserve feed identities.')
                for path in options['archives']:
                    feeds.append((path, dict(id=f"{options['source']}:{path.stem}", country_codes=[options['country']],
                                             name=path.stem, source_url='https://nap.transportes.gob.es/',
                                             license_url='https://nap.transportes.gob.es/licencia-datos')))
                partial = True
            if not feeds: raise ValueError('Supply GTFS archives or a manifest.')
            records = defaultdict(list)
            metadata, failures = [], []
            candidates = Outing.objects.select_related('trail').only('pk', 'geometry', 'public_transport', 'trail__source_id')
            if options['missing_only']:
                candidates = candidates.filter(public_transport={})
            catalogue = list(candidates)
            hashes = {o.pk: geometry_hash(o.geometry) for o in catalogue}
            outing_ids = list(hashes) if options['missing_only'] else None
            if options['missing_only'] and not catalogue:
                self.stdout.write('All outings already have a transport check.')
                return
            signature = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()
            cache_dir = options['cache_directory']; cache_dir.mkdir(parents=True, exist_ok=True)
            for path, feed in feeds:
                reader = None
                try:
                    sha = hashlib.sha256(path.read_bytes()).hexdigest()
                    if feed.get('sha256') and sha != feed['sha256']:
                        raise ValueError('Archive checksum mismatch')
                    cache_key = hashlib.sha256(f"{feed['id']}:{sha}:{reference}:{signature}:{options['unverified']}:v4".encode()).hexdigest()
                    cache_path = cache_dir / (cache_key + '.json')
                    if cache_path.exists():
                        built = json.loads(cache_path.read_text())
                    else:
                        reader = GTFS(path)
                        stops = reader.stops()
                        matches = spatial_matches(stops, outing_ids) if outing_ids is not None else spatial_matches(stops)
                        evidence = {} if options['unverified'] or not matches else reader.services({x[1] for x in matches}, reference)
                        matched = defaultdict(list)
                        for pk, stop_id, distance, trailhead, lon, lat, track_hash in matches:
                            if track_hash != hashes.get(pk): raise ValueError('Trail geometry changed during processing; retry')
                            services = evidence.get(stop_id, [])
                            if not options['unverified'] and not services: continue
                            stop = dict(stops[stop_id], feed_id=feed['id'], services=services,
                                        checked_at=feed.get('fetched_at', checked), source_url=feed.get('source_url'),
                                        distance_m=round(distance, 2), trailhead_distance_m=round(trailhead, 2),
                                        joining_point={'longitude': lon, 'latitude': lat})
                            matched[pk].append(stop)
                        built = dict(matches=matched, warnings=reader.warnings, stop_count=len(stops))
                        cache_path.write_text(json.dumps(built, ensure_ascii=False))
                    if not options['unverified']:
                        if reader is None: reader = GTFS(path)
                        valid_from, valid_until = reader.validity()
                        # Apply declared feed validity even to previously cached evidence.
                        if valid_from or valid_until:
                            for stops in built['matches'].values():
                                for stop in stops:
                                    for service in stop['services']:
                                        clipped = []
                                        for start, end in service['dates']:
                                            start = max(start, valid_from.isoformat()) if valid_from else start
                                            end = min(end, valid_until.isoformat()) if valid_until else end
                                            if start <= end: clipped.append([start, end])
                                        service['dates'] = clipped
                                    stop['services'] = [s for s in stop['services'] if s['dates']]
                    for pk, stops in built['matches'].items():
                        records[int(pk)].extend(s for s in stops if options['unverified'] or s['services'])
                    metadata.append({**feed, 'sha256': sha, 'warnings': built['warnings']})
                    if any(w.startswith('Skipped ') for w in built['warnings']): partial = True
                    self.stdout.write(f"{feed['id']}: {built['stop_count']} stops, {sum(map(len, built['matches'].values()))} retained matches")
                except (OSError, ValueError, KeyError, zipfile.BadZipFile, UnicodeError) as error:
                    failures.append({'id': feed['id'], 'reason': str(error)})
                    self.stderr.write(f"{feed['id']}: {error}")
                finally:
                    if reader is not None: reader.close()
            if not metadata:
                raise ValueError('No valid feeds; existing snapshot preserved.')
            if failures and not options['allow_partial']:
                raise ValueError(f'{len(failures)} feeds failed validation; existing snapshot preserved. Fix feeds or explicitly use --allow-partial. Successful feed builds are cached.')
            if failures:
                partial = True
                failed_ids = {x['id'] for x in failures}
                for outing in catalogue:
                    old = outing.public_transport
                    if old.get('geometry_hash') == hashes[outing.pk] and old.get('service_verification') == ('unverified' if options['unverified'] else 'scheduled'):
                        records[outing.pk].extend(s for s in old.get('stops', []) if s.get('feed_id') in failed_ids)
            outings = {}
            for outing in catalogue:
                outings[outing.trail.source_id] = finalize(records.get(outing.pk, []), reference,
                    verified=not options['unverified'], geometry=hashes[outing.pk],
                    feeds=metadata, checked_at=checked, partial=partial)
            result = dict(version=VERSION, created_at=checked, feeds=metadata, outings=outings,
                          failures=failures, coverage_partial=partial, service_verification='unverified' if options['unverified'] else 'scheduled')
            if options['missing_only']:
                result['missing_only'] = True
            size = len(json.dumps(result).encode())
            self.stdout.write(f'{len(outings)} outings; {len(records)} with transport evidence; snapshot {size / 1024 / 1024:.2f} MB')
            if options['dry_run']: return
            if options['output']:
                options['output'].parent.mkdir(parents=True, exist_ok=True)
                temporary = options['output'].with_suffix('.tmp')
                temporary.write_text(json.dumps(result, ensure_ascii=False))
                temporary.replace(options['output'])
                self.stdout.write(f"Exported {options['output']}; database unchanged")
            else:
                metadata = None if options['missing_only'] else {k: v for k, v in result.items() if k != "outings"}
                count = publish(outings, metadata=metadata, missing_only=options['missing_only'])
                self.stdout.write(self.style.SUCCESS(f'Transport snapshot published atomically for {count} outings.'))
        except (OSError, ValueError, KeyError, zipfile.BadZipFile, UnicodeError) as error:
            raise CommandError(str(error)) from error

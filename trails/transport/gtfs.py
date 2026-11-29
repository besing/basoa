"""Streaming GTFS reader and compact, date-based passenger-service evidence."""
import csv
import io
import math
import zipfile
from collections import defaultdict
from datetime import date, timedelta
from zoneinfo import ZoneInfo
from .websites import safe_url

WEEKDAYS = ('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday')


def parse_date(value):
    return date.fromisoformat(f'{value[:4]}-{value[4:6]}-{value[6:8]}')


def date_ranges(days):
    result = []
    for day in sorted(set(days)):
        if result and day <= date.fromisoformat(result[-1][1]) + timedelta(days=1):
            result[-1][1] = day.isoformat()
        else:
            result.append([day.isoformat(), day.isoformat()])
    return result


def range_days(ranges):
    for start, end in ranges:
        day, last = date.fromisoformat(start), date.fromisoformat(end)
        while day <= last:
            yield day
            day += timedelta(days=1)


def qualifies(ranges, reference):
    first, last = (reference - timedelta(days=28)).isoformat(), (reference + timedelta(days=28)).isoformat()
    return any(start <= last and end >= first for start, end in ranges)


def mode_name(value):
    value = int(value)
    if value == 0 or 900 <= value < 1000: return 'tram'
    if value == 1 or 400 <= value < 500: return 'metro'
    if value == 2 or 100 <= value < 200 or 300 <= value < 400: return 'train'
    if value == 3 or 700 <= value < 800: return 'bus'
    if 200 <= value < 300: return 'coach'
    if value == 4 or 1000 <= value < 1100 or value == 1200: return 'ferry'
    if value == 7 or 1400 <= value < 1500: return 'funicular'
    if value in (5, 6) or 1300 <= value < 1400: return 'cable transport'
    if value == 11 or 800 <= value < 900: return 'trolleybus'
    if value == 12: return 'monorail'
    if value == 1100: return 'air'
    return 'public transport'


class GTFS:
    def __init__(self, path):
        self.archive = zipfile.ZipFile(path)
        self.files = {}
        for item in self.archive.infolist():
            name = item.filename.rsplit('/', 1)[-1]
            if not name.endswith('.txt'): continue
            if name in self.files:
                self.close()
                raise ValueError(f'Ambiguous GTFS member: {name}')
            if item.file_size > 2_000_000_000 or (item.compress_size and item.file_size / item.compress_size > 1000):
                self.close()
                raise ValueError('GTFS member exceeds resource limits')
            self.files[name] = item
        self.warnings = []
        if 'agency.txt' not in self.files:
            alternatives = [name for name in self.files if name.startswith('agency_')]
            if len(alternatives) == 1:
                self.files['agency.txt'] = self.files[alternatives[0]]
                self.warnings.append('Nonstandard agency filename accepted: ' + alternatives[0])

    def close(self):
        self.archive.close()

    def rows(self, name, required=(), optional=False):
        if name not in self.files:
            if optional: return
            raise ValueError(f'Missing {name}')
        with self.archive.open(self.files[name]) as raw:
            reader = csv.DictReader(io.TextIOWrapper(raw, encoding='utf-8-sig', newline=''), skipinitialspace=True)
            if reader.fieldnames:
                reader.fieldnames = [field.strip() for field in reader.fieldnames]
            if optional and not reader.fieldnames:
                self.warnings.append(f'{name}: empty optional file')
                return
            if not set(required) <= set(reader.fieldnames or []):
                raise ValueError(f'{name}: missing required columns')
            for row in reader:
                if None in row:
                    raise ValueError(f'{name}: malformed row')
                yield {key: value.strip() if value is not None else "" for key, value in row.items()}

    def stops(self):
        result = {}
        for row in self.rows('stops.txt', ('stop_id', 'stop_name', 'stop_lat', 'stop_lon')):
            if row.get('location_type', '') not in ('', '0'): continue
            key = row['stop_id']
            if not key or key in result:
                raise ValueError('Missing or duplicate stop ID')
            if not row['stop_lat'] or not row['stop_lon']:
                self.warnings.append(f'Skipped stop {key}: missing coordinates')
                continue
            lat, lon = float(row['stop_lat']), float(row['stop_lon'])
            if not math.isfinite(lat) or not math.isfinite(lon) or not -90 <= lat <= 90 or not -180 <= lon <= 180:
                raise ValueError('invalid stop coordinates')
            result[key] = dict(stop_id=key, name=row['stop_name'], latitude=lat, longitude=lon,
                               parent_station=row.get('parent_station', ''), website_url=safe_url(row.get('stop_url')))
        if not result: raise ValueError('No passenger stops found; existing snapshot preserved.')
        return result

    def validity(self):
        rows = list(self.rows('feed_info.txt', optional=True))
        starts = [parse_date(row['feed_start_date']) for row in rows if row.get('feed_start_date')]
        ends = [parse_date(row['feed_end_date']) for row in rows if row.get('feed_end_date')]
        return (max(starts) if starts else None, min(ends) if ends else None)

    def services(self, stop_ids, reference):
        """Only retain service evidence for stops that spatially match the catalogue."""
        first, last = reference - timedelta(days=30), reference + timedelta(days=90)
        valid_from, valid_until = self.validity()
        if valid_from: first = max(first, valid_from)
        if valid_until: last = min(last, valid_until)
        if first > last: return {}
        calendars = {}
        for row in self.rows('calendar.txt', ('service_id', *WEEKDAYS, 'start_date', 'end_date'), optional=True):
            start, end = max(first, parse_date(row['start_date'])), min(last, parse_date(row['end_date']))
            days = set()
            while start <= end:
                if row[WEEKDAYS[start.weekday()]] == '1': days.add(start)
                start += timedelta(days=1)
            calendars[row['service_id']] = days
        has_calendar = 'calendar.txt' in self.files or 'calendar_dates.txt' in self.files
        if not has_calendar: raise ValueError('Missing service calendars; use explicit --unverified to import stops only.')
        for row in self.rows('calendar_dates.txt', ('service_id', 'date', 'exception_type'), optional=True):
            day = parse_date(row['date'])
            calendars.setdefault(row['service_id'], set())
            if first <= day <= last:
                days = calendars.setdefault(row['service_id'], set())
                if row['exception_type'] == '1': days.add(day)
                elif row['exception_type'] == '2': days.discard(day)
                else: raise ValueError('Invalid calendar exception type')
        agencies = {}
        for row in self.rows('agency.txt', ('agency_name', 'agency_timezone')):
            ZoneInfo(row['agency_timezone'])
            agencies[row.get('agency_id', '')] = (row['agency_name'], row['agency_timezone'], safe_url(row.get('agency_url')))
        routes = {}
        for row in self.rows('routes.txt', ('route_id', 'route_type')):
            agency = agencies.get(row.get('agency_id', ''))
            if agency is None and len(agencies) == 1: agency = next(iter(agencies.values()))
            if agency is None: raise ValueError('Route references an unknown agency')
            routes[row['route_id']] = (mode_name(row['route_type']), *agency,
                                      row.get('route_short_name') or row.get('route_long_name') or row['route_id'],
                                      safe_url(row.get('route_url')))
        trips = {}
        rejected_trips = set()
        for row in self.rows('trips.txt', ('trip_id', 'route_id', 'service_id')):
            if row['route_id'] not in routes:
                self.warnings.append(f"Skipped trip {row['trip_id']}: unknown route")
                rejected_trips.add(row['trip_id'])
                continue
            if row['service_id'] not in calendars:
                self.warnings.append(f"Skipped trip {row['trip_id']}: unknown service calendar")
                rejected_trips.add(row['trip_id'])
                continue
            trips[row['trip_id']] = (row['service_id'], routes[row['route_id']])
        for row in self.rows('frequencies.txt', ('trip_id', 'start_time', 'end_time', 'headway_secs'), optional=True):
            if row['trip_id'] in rejected_trips: continue
            if row['trip_id'] not in trips or int(row['headway_secs']) <= 0:
                raise ValueError('Invalid frequency service')
        evidence = defaultdict(lambda: defaultdict(set))
        for row in self.rows('stop_times.txt', ('trip_id', 'stop_id', 'stop_sequence')):
            stop = row['stop_id']
            if stop not in stop_ids: continue
            if row['trip_id'] in rejected_trips: continue
            if row['trip_id'] not in trips: raise ValueError('Stop time references an unknown trip')
            pickup, dropoff = row.get('pickup_type') or '0', row.get('drop_off_type') or '0'
            if pickup == dropoff == '1': continue
            if pickup not in ('0', '1', '2', '3') or dropoff not in ('0', '1', '2', '3'):
                raise ValueError('Invalid passenger boarding restriction')
            service, route = trips[row['trip_id']]
            if route[0] == 'air': continue
            value = row.get('departure_time') or row.get('arrival_time') or ''
            offset = 0
            if value:
                parts = value.split(':')
                if len(parts) != 3 or not all(part.isdigit() for part in parts):
                    raise ValueError('Invalid GTFS time')
                hour, minute, second = map(int, parts)
                if hour > 167 or minute > 59 or second > 59:
                    raise ValueError('Invalid GTFS time')
                offset = hour // 24
            booking = pickup in ('2', '3') or dropoff in ('2', '3') or bool(row.get('pickup_booking_rule_id') or row.get('drop_off_booking_rule_id'))
            mode, operator, tz, agency_url, line, route_url = route
            key = (mode, operator, tz, booking, pickup != '1', dropoff != '1', route_url or agency_url, agency_url)
            evidence[stop][key].update(d + timedelta(days=offset) for d in calendars[service])
        return {stop: [dict(mode=k[0], operator=k[1], timezone=k[2], booking_required=k[3],
                            boarding=k[4], alighting=k[5], website_url=k[6], operator_url=k[7], dates=date_ranges(days))
                       for k, days in groups.items() if days]
                for stop, groups in evidence.items()}

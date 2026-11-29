"""Presentation-only grouping; platform identities and imported data stay intact."""
import math
import unicodedata

STATION_MODES = {'train', 'metro', 'tram', 'funicular', 'cable transport', 'monorail'}


def normalized_name(name):
    return ' '.join(''.join(c if c.isalnum() else ' ' for c in unicodedata.normalize('NFKC', name).casefold()).split())


def distance_m(a, b):
    lon1, lat1, lon2, lat2 = map(math.radians, (*a, *b))
    value = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6371000 * 2 * math.asin(min(1, math.sqrt(value)))


class StationGroups:
    def __init__(self):
        self.groups = []
        self.candidates = {}

    def get(self, stop):
        modes = tuple(sorted(stop['modes']))
        position = (round(stop['longitude'], 6), round(stop['latitude'], 6))
        # Bus directions remain distinct; station platforms can be spread out.
        key = (modes, normalized_name(stop['name'])) if STATION_MODES.intersection(modes) else (modes, position)
        parent = stop.get('parent_station')
        parent_key = (modes, stop['feed_id'], parent) if parent else None
        candidates = self.candidates.get(parent_key, []) + self.candidates.get(key, [])
        for group in candidates:
            if distance_m(group['anchor'], position) <= 250:
                break
        else:
            group = dict(anchor=position, positions=set(), names=set(), modes=set(), operators=set(), outing_ids=set(),
                         members={}, websites={}, distances={}, verified=True, booking_required=False)
            self.groups.append(group)
        for lookup in [key, parent_key] if parent_key else [key]:
            bucket = self.candidates.setdefault(lookup, [])
            if not any(candidate is group for candidate in bucket):
                bucket.append(group)
        group['positions'].add(position)
        return group


def station_features(records):
    groups = StationGroups()
    for outing_id, data in records:
        for stop in data.get('stops', []):
            group = groups.get(stop)
            for website in stop.get('websites', []):
                group['websites'][website['url']] = website
            group['names'].add(stop['name'])
            group['modes'].update(stop['modes'])
            group['operators'].update(stop['operators'])
            group['outing_ids'].add(outing_id)
            group['distances'][str(outing_id)] = min(group['distances'].get(str(outing_id), float('inf')), stop['distance_m'])
            identity = (stop['feed_id'], stop['stop_id'])
            group['members'][identity] = dict(feed_id=identity[0], stop_id=identity[1], name=stop['name'])
            group['verified'] &= data['service_verification'] == 'scheduled'
            group['booking_required'] |= stop.get('booking_required', False)
    priority = ['train', 'metro', 'tram', 'coach', 'bus', 'ferry', 'funicular', 'cable transport', 'trolleybus', 'monorail']
    features = []
    for index, group in enumerate(groups.groups):
        lon = sum(point[0] for point in group['positions']) / len(group['positions'])
        lat = sum(point[1] for point in group['positions']) / len(group['positions'])
        modes = sorted(group['modes'])
        features.append(dict(type='Feature', id=index, geometry=dict(type='Point', coordinates=[lon, lat]), properties=dict(
            name=' / '.join(sorted(group['names'])), modes=modes, operators=sorted(group['operators']),
            websites=list(group['websites'].values()),
            icon=next((mode for mode in priority if mode in modes), 'public transport'),
            outing_ids=sorted(group['outing_ids']), members=list(group['members'].values()),
            distance_m=min(group['distances'].values()), distances=group['distances'],
            service_verification='scheduled' if group['verified'] else 'unverified', booking_required=group['booking_required'])))
    return features

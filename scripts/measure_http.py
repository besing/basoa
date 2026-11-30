"""Record body/wire sizes and timings without saving payloads or credentials."""
import argparse
import gzip
import json
import time
from urllib.request import Request, build_opener, ProxyHandler


def measure(origin, path, encoding):
    start = time.monotonic()
    opener = build_opener(ProxyHandler({}))
    with opener.open(Request(origin.rstrip('/') + path, headers={'Accept-Encoding': encoding}), timeout=120) as response:
        wire = response.read()
        actual = response.headers.get('Content-Encoding', 'identity')
        raw = gzip.decompress(wire) if actual == 'gzip' else wire
        row = dict(path=path, requested_encoding=encoding, encoding=actual, status=response.status,
                   wire_bytes=len(wire), raw_bytes=len(raw), gzip6_bytes=len(gzip.compress(raw, compresslevel=6)),
                   seconds=round(time.monotonic() - start, 3), vary=', '.join(response.headers.get_all('Vary', [])))
        try:
            data = json.loads(raw)
            row.update({key: data[key] for key in ['count', 'page', 'pages'] if key in data})
            for key in ['features', 'map_results', 'results']:
                if key in data:
                    row[key + '_count'] = len(data[key])
        except (ValueError, TypeError):
            pass
        return row


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('origin')
    parser.add_argument('--path', action='append')
    args = parser.parse_args()
    paths = args.path or ['/live/', '/', '/api/v1/outings/1/', '/api/v1/outings/1/track/',
                          '/api/v1/outings/1/elevation/', '/outings/1/track.gpx']
    if not args.path:
        for radius in [5, 50, 200]:
            for filters in ['', '&circular_only=true', '&public_transport_only=true', '&trail_query=Bilbao']:
                query = f'lon=-2.935&lat=43.263&radius_km={radius}{filters}'
                paths.extend(['/api/v1/outings/?include=map&' + query, '/api/v1/transport-stops/?' + query])
        paths.append('/api/v1/outings/?include=map&lon=0&lat=0&radius_km=5')
    for path in paths:
        for encoding in ['identity', 'gzip']:
            try:
                print(json.dumps(measure(args.origin, path, encoding)), flush=True)
            except Exception as error:
                print(json.dumps(dict(path=path, error=type(error).__name__)), flush=True)

"""Exercise combined ingress, compression and a small bounded visitor workload."""
import argparse
import concurrent.futures
import gzip
import json
import time
from urllib.request import Request, build_opener, ProxyHandler


def fetch(origin, path, headers=None):
    opener = build_opener(ProxyHandler({}))
    start = time.monotonic()
    try:
        response = opener.open(Request(origin + path, headers=headers or {}), timeout=120)
    except Exception as error:
        raise RuntimeError(f'{path}: {error}') from error
    with response:
        wire = response.read()
        body = gzip.decompress(wire) if response.headers.get('Content-Encoding') == 'gzip' else wire
        headers = dict(response.headers)
        headers['Vary'] = ', '.join(response.headers.get_all('Vary', []))
        return response.status, headers, body, time.monotonic() - start, len(wire)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('origin')
    parser.add_argument('--seconds', type=int, default=90)
    args = parser.parse_args()
    ready_deadline = time.monotonic() + 180
    while True:
        try:
            assert fetch(args.origin, '/live/')[0] == 200
            break
        except Exception:
            if time.monotonic() >= ready_deadline:
                raise
            time.sleep(1)
    query = 'lon=-2.935&lat=43.263&radius_km=50'
    paths = ['/live/', '/', '/api/v1/outings/?include=map&' + query,
             '/api/v1/transport-stops/?' + query, '/api/v1/outings/1/elevation/',
             '/api/v1/outings/1/track/', '/outings/1/track.gpx', '/static/admin/css/base.css']
    for path in paths:
        identity = fetch(args.origin, path, {'Accept-Encoding': 'identity'})
        encoded = fetch(args.origin, path, {'Accept-Encoding': 'gzip'})
        # Django renders per-request CSRF tokens only in admin (tested separately).
        assert identity[2] == encoded[2], path
        assert identity[0] == encoded[0] == 200, path
        if len(identity[2]) > 512:
            assert encoded[1].get('Content-Encoding') == 'gzip', (path, encoded[1])
            assert 'Accept-Encoding' in encoded[1].get('Vary', ''), path
        print(json.dumps(dict(path=path, raw_bytes=len(identity[2]), wire_bytes=encoded[4],
                              seconds=round(encoded[3], 3))), flush=True)
    admin = fetch(args.origin, '/admin/login/', {'Accept-Encoding': 'gzip'})
    assert b'csrfmiddlewaretoken' in admin[2] and admin[2].strip().endswith(b'</html>')
    assert 'Content-Encoding' not in admin[1]
    # Invalid login must pass CSRF and reach form validation, without any account mutation.
    import re
    token = re.search(rb'name="csrfmiddlewaretoken" value="([^"]+)"', admin[2]).group(1).decode()
    from urllib.parse import urlencode
    request = Request(args.origin + '/admin/login/', data=urlencode(dict(
        csrfmiddlewaretoken=token, username='nonexistent-consolidation-check', password='invalid')).encode(),
        headers={'Cookie': admin[1]['Set-Cookie'].split(';')[0], 'Origin': args.origin})
    with build_opener(ProxyHandler({})).open(request, timeout=30) as response:
        assert response.status == 200 and b'Please enter the correct' in response.read()
    if args.seconds <= 0:
        print(json.dumps(dict(admin_csrf="passed")), flush=True)
        return
    deadline = time.monotonic() + args.seconds
    work = ['/live/', '/api/v1/outings/?include=map&' + query,
            '/api/v1/transport-stops/?' + query.replace('50', '200'),
            '/outings/1/', '/api/v1/outings/1/elevation/', '/outings/1/track.gpx']
    def visitor(index):
        durations = []
        while time.monotonic() < deadline:
            for path in work[index:] + work[:index]:
                status, _, _, elapsed, _ = fetch(args.origin, path, {'Accept-Encoding': 'gzip'})
                assert status == 200
                durations.append(elapsed)
                if time.monotonic() >= deadline:
                    break
        return durations
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        durations = sum(pool.map(visitor, range(3)), [])
    durations.sort()
    print(json.dumps(dict(requests=len(durations), seconds=args.seconds,
                          p95_seconds=round(durations[int(.95 * (len(durations) - 1))], 3),
                          max_seconds=round(max(durations), 3))), flush=True)


if __name__ == '__main__':
    main()

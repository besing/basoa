"""Small anonymous JSON cache, invalidated by database snapshot and Madrid date.

A snapshot includes in-progress transactions as well as the next transaction ID:
commit/rollback therefore changes the key even if no new transaction starts.
No cache lookup runs on process liveness paths. Imports need no cache hook.
"""
from collections import OrderedDict
from functools import wraps
import threading
import time

from django.db import connection
from django.http import HttpResponse
from django.utils import timezone
from django.utils.cache import patch_vary_headers

MAX_BYTES = 12 * 1024 * 1024
MAX_ENTRY_BYTES = 3 * 1024 * 1024
TTL = 60
_store = OrderedDict()
_lock = threading.Lock()
# Fixed stripes bound synchronization memory even for arbitrary query strings.
_stripes = [threading.Lock() for _ in range(16)]
_size = 0


def _get(key):
    global _size
    with _lock:
        for expired in [k for k, (_, _, expiry) in _store.items() if expiry <= time.monotonic()]:
            body, _, _ = _store.pop(expired)
            _size -= len(body)
        if key in _store:
            _store.move_to_end(key)
            return _store[key][:2]


def _put(key, body, headers):
    global _size
    if len(body) > MAX_ENTRY_BYTES or len(repr(headers)) > 8192:
        return
    with _lock:
        if key in _store:
            _size -= len(_store.pop(key)[0])
        while _store and (_size + len(body) > MAX_BYTES or len(_store) >= 64):
            _size -= len(_store.popitem(last=False)[1][0])
        _store[key] = body, headers, time.monotonic() + TTL
        _size += len(body)


def public_json_cache(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        accept = request.headers.get('Accept', '*/*')
        if (request.method != 'GET' or request.COOKIES or request.headers.get('Authorization')
                or 'text/html' in accept or connection.in_atomic_block
                or len(request.get_full_path()) > 8192 or len(accept) > 1024):
            return view(request, *args, **kwargs)
        # This is a real visitor request, so querying Neon here is intentional.
        # Snapshot acquisition is read-only and does not itself assign a txid.
        with connection.cursor() as cursor:
            cursor.execute('SELECT pg_current_snapshot()::text')
            snapshot = cursor.fetchone()[0]
        query = tuple(sorted((k, tuple(request.GET.getlist(k))) for k in request.GET))
        key = (request.path, query, accept, snapshot, timezone.localdate().isoformat())
        with _stripes[hash(key) % len(_stripes)]:
            cached = _get(key)
            if cached is not None:
                body, headers = cached
                return HttpResponse(body, headers=headers)
            response = view(request, *args, **kwargs)
            if response.status_code != 200 or response.cookies:
                return response
            if getattr(getattr(response, 'accepted_renderer', None), 'format', None) != 'json':
                return response
            response.render()
            body = bytes(response.content)
            patch_vary_headers(response, ['Cookie'])
            headers = dict(response.items())
            # Never enable shared public caching or bypass normal security headers.
            headers['Cache-Control'] = 'private, no-store'
            response['Cache-Control'] = headers['Cache-Control']
            _put(key, body, headers)
            return response
    return wrapped

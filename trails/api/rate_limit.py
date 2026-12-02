"""Request limits for the single-worker deployment."""
import re
from ipaddress import ip_address
from threading import Lock
from time import monotonic

from django.conf import settings
from django.http import JsonResponse


LIMITS = {
    "/api/v1/locations/": ("autocomplete", 30),
    "/api/v1/locations/reverse/": ("reverse", 5),
    "/api/v1/outings/": ("search", 60),
    "/api/v1/transport-stops/": ("search", 60),
}
WEATHER_PATH = re.compile(r"/api/v1/outings/[0-9]+/weather/")


class PublicApiRateLimit:
    def __init__(self, get_response):
        self.get_response = get_response
        self.lock = Lock()
        self.window = None
        self.counts = {}

    def __call__(self, request):
        path = request.path_info.rstrip("/") + "/"
        rule = LIMITS.get(path)
        if WEATHER_PATH.fullmatch(path):
            rule = ("weather", 30)
        if rule is not None:
            scope, limit = rule
            peer = request.META.get("REMOTE_ADDR", "")
            ip = peer
            if settings.TRUST_INGRESS_CLIENT_IP and peer in {"127.0.0.1", "::1"}:
                try:
                    ip = str(ip_address(request.META.get("HTTP_X_BASOA_CLIENT_IP", "")))
                except ValueError:
                    pass
            with self.lock:
                window, elapsed = divmod(int(monotonic()), 60)
                if self.window != window:
                    self.counts.clear()
                    self.window = window
                key = (scope, ip)
                count = self.counts.get(key, 0)
                if count >= limit:
                    return JsonResponse(
                        {"detail": "Too many requests. Try again shortly."},
                        status=429,
                        headers={"Retry-After": str(60 - elapsed), "Cache-Control": "no-store"},
                    )
                self.counts[key] = count + 1
        return self.get_response(request)

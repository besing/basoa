from pathlib import Path

from django.conf import settings
from django.contrib import admin
from django.http import JsonResponse
from django.db import connection, DatabaseError
from django.urls import path, re_path
from django.views.static import serve
from trails import views
from trails.api import views as api
from trails.api import discovery, locations, transport
from drf_spectacular.views import SpectacularAPIView

from basoa.version import version


def process_health(request):
    response = JsonResponse({"process": "ready"})
    response["Cache-Control"] = "no-store"
    return response


def health(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT PostGIS_Version()")
            cursor.fetchone()
    except DatabaseError:
        return JsonResponse({"database": "unavailable"}, status=503)
    return JsonResponse({"database": "ready"})


urlpatterns = [
    path("api/v1/locations/", locations.search),
    path("api/v1/locations/reverse/", locations.reverse),
    path("api/v1/locations/<str:pk>/", locations.detail),
    path("api/schema/", SpectacularAPIView.as_view(), name="api-schema"),
    path("api/v1/origins/", api.origins),
    path("api/v1/outings/", api.search),
    path("api/v1/trail-directory/", discovery.catalogue),
    path("api/v1/trail-directory/ids/", discovery.trail_ids),
    path("api/v1/trail-directory/province/<slug:group>/", discovery.catalogue),
    path("api/v1/map-tracks/", api.map_tracks),
    path("api/v1/transport-stops/", transport.stops),
    path("api/v1/outings/<int:pk>/", api.detail, name="outing-detail"),
    path("api/v1/outings/<int:pk>/track/", api.track),
    path("api/v1/outings/<int:pk>/elevation/", api.elevation_profile),
    path("api/v1/outings/<int:pk>/weather/", api.weather),
    path("outings/<int:pk>/track.gpx", views.gpx, name="outing-gpx"),
    path("health/", health, name="health"),
    path("version", version, name="version"),
    path("process-health/", process_health, name="process-health"),
    path("admin/", admin.site.urls),
]

if settings.DEBUG:
    urlpatterns += [
        re_path(
            r"^photos/(?P<path>[a-f0-9]{64}\.webp)$",
            serve,
            {"document_root": Path(__file__).resolve().parents[1] / ".local/trail-photos/objects"},
        ),
    ]

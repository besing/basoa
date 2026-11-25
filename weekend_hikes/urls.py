from django.contrib import admin
from django.http import JsonResponse
from django.db import connection, DatabaseError
from django.urls import path
from trails import views


def health(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT PostGIS_Version()")
            cursor.fetchone()
    except DatabaseError:
        return JsonResponse({"database": "unavailable"}, status=503)
    return JsonResponse({"database": "ready"})


urlpatterns = [
    path("", views.home, name="home"),
    path("outings/<int:pk>/", views.detail, name="outing-detail"),
    path("outings/<int:pk>/track.gpx", views.gpx, name="outing-gpx"),
    path("health/", health, name="health"),
    path("admin/", admin.site.urls),
]

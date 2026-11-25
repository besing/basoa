from urllib.parse import urlencode
from django.contrib.gis.geos import Point
from django.core.paginator import Paginator, EmptyPage
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError
from trails.forms import ORIGINS
from trails.models import Outing
from trails.services import active_notices, outing_elevation, nearby_outings
from trails.weather import weather_for
from .serializers import (SearchSerializer, OriginSerializer, SearchResponseSerializer, DetailSerializer, TrackSerializer, WeatherSerializer)


def present(outing, geometry=False):
    province = outing.trail.start_province
    result = {
        "id": outing.pk, "name": outing.name, "route_code": outing.trail.route_code,
        "walking_distance_m": outing.walking_length_m,
        "origin_distance_m": outing.origin_distance.m if hasattr(outing, "origin_distance") else None,
        "trailhead": {"latitude": outing.walking_start.y, "longitude": outing.walking_start.x},
        "province": province.name if province else None,
        "community": province.community if province else None,
    }
    if geometry:
        result["geometry"] = {"type": "MultiLineString", "coordinates": outing.geometry.coords}
    return result


@extend_schema(responses=OriginSerializer(many=True))
@api_view(["GET"])
def origins(request):
    return Response(OriginSerializer([{"name": name, "longitude": point[0], "latitude": point[1]} for name, point in ORIGINS.items()], many=True).data)


@extend_schema(operation_id="search_outings", parameters=[SearchSerializer], responses=SearchResponseSerializer)
@api_view(["GET"])
def search(request):
    query = SearchSerializer(data=request.query_params)
    query.is_valid(raise_exception=True)
    values = query.validated_data
    origin = Point(values["lon"], values["lat"], srid=4326)
    records = nearby_outings(origin, values["radius_km"])
    paginator = Paginator(records, 25)
    try:
        page = paginator.page(values["page"])
    except EmptyPage:
        raise ValidationError({"page": ["This page does not exist."]})
    return Response(SearchResponseSerializer({
        "count": paginator.count, "page": page.number, "pages": paginator.num_pages,
        "parameters": values, "next_page": page.next_page_number() if page.has_next() else None,
        "previous_page": page.previous_page_number() if page.has_previous() else None,
        "results": [present(record, values.get("include") == "geometry") for record in page],
    }).data)


def get_outing(pk):
    return get_object_or_404(Outing.objects.select_related("trail__start_province"), pk=pk)


@extend_schema(responses=DetailSerializer)
@api_view(["GET"])
def detail(request, pk):
    outing = get_outing(pk)
    result = present(outing)
    params = urlencode({"api": 1, "destination": f"{outing.walking_start.y},{outing.walking_start.x}", "travelmode": "driving"})
    result.update({
        "circular": len(outing.geometry) == 1 and outing.geometry[0].closed,
        "elevation": outing_elevation(outing), "difficulty": outing.difficulty or None,
        "surface": outing.surface or None, "duration": outing.duration_label or None,
        "notices": list(active_notices().filter(trail=outing.trail).values("summary", "source_url")),
        "source": {"url": outing.trail.source_url, "attribution": outing.trail.attribution,
                   "id": outing.trail.source_id, "edited_on": outing.trail.source_date},
        "maps_url": f"https://www.google.com/maps/dir/?{params}",
        "osm_url": f"https://www.openstreetmap.org/?mlat={outing.walking_start.y}&mlon={outing.walking_start.x}#map=16/{outing.walking_start.y}/{outing.walking_start.x}",
        "gpx_url": f"/outings/{outing.pk}/track.gpx",
    })
    return Response(DetailSerializer(result).data)


@extend_schema(responses=TrackSerializer)
@api_view(["GET"])
def track(request, pk):
    return Response(TrackSerializer(present(get_outing(pk), True)["geometry"]).data)


@extend_schema(responses=WeatherSerializer)
@api_view(["GET"])
def weather(request, pk):
    forecast = weather_for(get_outing(pk))
    return Response(WeatherSerializer({"status": ("stale" if forecast["stale"] else "fresh") if forecast else "unavailable", "forecast": forecast}).data)

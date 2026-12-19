import json

from .cache import public_json_cache
from .route_metrics import filter_route_metrics
from urllib.parse import urlencode
from django.contrib.gis.db.models import MultiLineStringField
from django.contrib.gis.geos import Point, Polygon
from django.core.paginator import Paginator, EmptyPage
from django.db.models import F, Func, TextField, Value
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError
from trails.forms import ORIGINS
from trails.transport.grouping import station_features
from trails.elevation_data import track_elevation_summary
from trails.models import Outing
from trails.services import (
    active_notices, nearby_outings, outing_elevation, outing_name, outing_networks,
    with_equivalent_sources, with_matching_track,
)
from trails.weather import weather_for
from trails.transport.presentation import with_transport_hash, filter_transport, outing_transport, catalogue_status
from .serializers import (SearchSerializer, OriginSerializer, SearchResponseSerializer, DetailSerializer, TrackSerializer, WeatherSerializer, ElevationProfileSerializer)


def present(outing, geometry=False):
    province = outing.trail.start_province
    notices = getattr(outing.trail, "current_notices", None)
    if notices is None:
        notices = active_notices().filter(trail=outing.trail)
    ascent, descent, _, _ = track_elevation_summary(outing.trail)
    result = {
        "public_transport": outing_transport(outing),
        "id": outing.pk, "name": outing_name(outing), "route_code": outing.trail.route_code,
        "walking_distance_m": outing.walking_length_m,
        "category": outing.trail.category,
        "source_id": outing.trail.source_id,
        "networks": outing_networks(outing),
        "ascent_m": ascent,
        "descent_m": descent,
        "route_distance_m": outing.route_distance.m if hasattr(outing, 'route_distance') else None,
        "route_shape": outing.route_shape,
        "quality_flags": outing.quality_flags,
        "weather_status": getattr(outing, "weather_status", "Weather not loaded"),
        "notices": [{"summary": n.summary, "source_url": n.source_url} for n in notices],
        "origin_distance_m": outing.origin_distance.m if hasattr(outing, "origin_distance") else None,
        "trailhead": {"latitude": outing.walking_start.y, "longitude": outing.walking_start.x},
        "province": province.name if province else None,
        "community": province.community if province else None,
    }
    if geometry:
        shape = getattr(outing, "map_geometry", None)
        if shape is None:
            shape = outing.geometry
        result["geometry"] = {"type": "MultiLineString", "coordinates": shape.coords}
    return result


def present_map(outing):
    ascent, descent, _, _ = track_elevation_summary(outing.trail)
    return dict(id=outing.pk, name=outing_name(outing), route_code=outing.trail.route_code,
                category=outing.trail.category, networks=outing_networks(outing), route_shape=outing.route_shape,
                walking_distance_m=outing.walking_length_m, ascent_m=ascent, descent_m=descent,
                trailhead=dict(latitude=outing.walking_start.y, longitude=outing.walking_start.x),
                notices=[dict(summary=n.summary, source_url=n.source_url) for n in outing.trail.current_notices],
                geometry=json.loads(outing.map_geometry))


@extend_schema(responses=OriginSerializer(many=True))
@api_view(["GET"])
def origins(request):
    return Response(OriginSerializer([{"name": name, "longitude": point[0], "latitude": point[1]} for name, point in ORIGINS.items()], many=True).data)


@extend_schema(operation_id="search_outings", parameters=[SearchSerializer], responses=SearchResponseSerializer)
@public_json_cache
@api_view(["GET"])
def search(request):
    query = SearchSerializer(data=request.query_params)
    query.is_valid(raise_exception=True)
    values = query.validated_data
    origin = None if values["nationwide"] else Point(values["lon"], values["lat"], srid=4326)
    trail_query = values.get("trail_query", "")
    records = with_transport_hash(nearby_outings(
        origin, values["radius_km"], values["circular_only"] and not trail_query, trail_query,
    ))
    records = with_equivalent_sources(records)
    if not trail_query and values["public_transport_only"]:
        records = filter_transport(records)
    if values.get("include") != "geometry":
        records = records.defer("geometry")
    records = filter_route_metrics(records, {} if trail_query else values)
    from django.db.models.functions import Lower
    records = records.annotate(sort_name=Lower('name'))
    sort_field = {'proximity': 'route_distance', 'distance': 'walking_length_m', 'ascent': 'sort_ascent', 'name': 'sort_name'}[values['sort']]
    ordering = F(sort_field).desc(nulls_last=True) if values['order'] == 'desc' else F(sort_field).asc(nulls_last=True)
    records = records.order_by(ordering, 'pk')
    paginator = Paginator(records, 25)
    try:
        page = paginator.page(values["page"])
    except EmptyPage:
        raise ValidationError({"page": ["This page does not exist."]})
    payload = {
        "transport_data": catalogue_status(),
        "count": paginator.count, "page": page.number, "pages": paginator.num_pages,
        "parameters": values, "next_page": page.next_page_number() if page.has_next() else None,
        "previous_page": page.previous_page_number() if page.has_previous() else None,
        "results": [present(record, values.get("include") == "geometry") for record in page],
    }
    if values.get('include') == 'map':
        if values['nationwide']:
            # Keep short tracks and multipart sections in the low-zoom overview.
            shape = Func(F('geometry'), Value(0.002), Value(True), function='ST_Simplify',
                         output_field=MultiLineStringField(srid=4326))
        else:
            shape = Func(F('geometry'), Value(0.00005), function='ST_SimplifyPreserveTopology',
                         output_field=MultiLineStringField(srid=4326))
        shape = Func(shape, function='ST_Multi', output_field=MultiLineStringField(srid=4326))
        mapped = records.alias(
            transport_geometry_hash=F('transport_geometry_hash'),
            transport_snapshot_hash=F('transport_snapshot_hash'),
            weather_status=F('weather_status'),
        ).select_related(None).select_related('trail').only(
            'id', 'name', 'route_shape', 'walking_length_m', 'walking_start', 'trail_id',
            'trail__id', 'trail__route_code', 'trail__category', 'trail__track_ascent_m',
            'trail__track_descent_m', 'trail__track_elevation_min_m', 'trail__track_elevation_max_m'
        ).annotate(map_geometry=Func(shape, function='ST_AsGeoJSON', output_field=TextField()))
        payload['map_results'] = [present_map(record) for record in mapped]
    return Response(SearchResponseSerializer(payload).data)


def detail_outings():
    records = Outing.objects.select_related("trail__start_province").only(
        "id", "name", "trail", "walking_start", "walking_length_m", "route_shape",
        "quality_flags", "public_transport", "photos", "ascent_m", "descent_m",
        "elevation_min_m", "elevation_max_m", "elevation_source", "difficulty",
        "surface", "duration_label", "trail__route_code", "trail__category",
        "trail__source_id", "trail__track_ascent_m", "trail__track_descent_m",
        "trail__track_elevation_min_m", "trail__track_elevation_max_m",
        "trail__published_surface", "trail__walking_use", "trail__source_url",
        "trail__attribution", "trail__source_date", "trail__start_province__name",
        "trail__start_province__community",
    )
    return with_equivalent_sources(with_matching_track(with_transport_hash(records)))


@extend_schema(responses=DetailSerializer)
@public_json_cache
@api_view(["GET"])
def detail(request, pk):
    outing = get_object_or_404(detail_outings(), pk=pk)
    result = present(outing)
    result["public_transport"] = outing_transport(outing, detail=True)
    result["public_transport"]["map_features"] = station_features([(outing.pk, result["public_transport"])])
    params = urlencode({"api": 1, "destination": f"{outing.walking_start.y},{outing.walking_start.x}", "travelmode": "driving"})
    result.update({
        "photos": outing.photos,
        "circular": outing.route_shape == "circular",
        "elevation": outing_elevation(outing), "difficulty": outing.difficulty or None,
        "surface": outing.surface or outing.trail.published_surface or None, "duration": outing.duration_label or None,
        "walking_use": outing.trail.walking_use or None,
        "source": {"url": outing.trail.source_url, "attribution": outing.trail.attribution,
                   "id": outing.trail.source_id, "edited_on": outing.trail.source_date},
        "additional_sources": [
            {"url": source.source_url, "attribution": source.attribution, "id": source.source_id}
            for source in outing.trail.equivalent_sources.all()
        ],
        "maps_url": f"https://www.google.com/maps/dir/?{params}",
        "osm_url": f"https://www.openstreetmap.org/?mlat={outing.walking_start.y}&mlon={outing.walking_start.x}#map=16/{outing.walking_start.y}/{outing.walking_start.x}",
        "gpx_url": f"/outings/{outing.pk}/track.gpx",
    })
    return Response(DetailSerializer(result).data)


@public_json_cache
@api_view(["GET"])
def map_tracks(request):
    try:
        west, south, east, north = (
            float(value) for value in request.query_params.get("bounds", "").split(",")
        )
    except ValueError:
        raise ValidationError({"bounds": "Expected west,south,east,north."})
    if not (
        -180 <= west < east <= 180 and -90 <= south < north <= 90
        and east - west <= 1 and north - south <= 1
    ):
        raise ValidationError({"bounds": "Expected a region no larger than one degree per side."})
    bounds = Polygon.from_bbox((west, south, east, north))
    bounds.srid = 4326
    shape = Func(F("geometry"), Value(0.00005), Value(True), function="ST_Simplify",
                 output_field=MultiLineStringField(srid=4326))
    rows = (Outing.objects.filter(geometry__intersects=bounds)
            .order_by("pk")
            .annotate(shape_json=Func(shape, function="ST_AsGeoJSON", output_field=TextField()))
            .values_list("pk", "shape_json")[:101])
    tracks = list(rows)
    return Response({
        "tracks": {pk: json.loads(geometry) for pk, geometry in tracks[:100]},
        "complete": len(tracks) <= 100,
    })


@extend_schema(responses=TrackSerializer)
@public_json_cache
@api_view(["GET"])
def track(request, pk):
    shape = get_object_or_404(Outing.objects.only("geometry"), pk=pk).geometry
    return Response(TrackSerializer({"type": "MultiLineString", "coordinates": shape.coords}).data)


@extend_schema(responses=WeatherSerializer)
@api_view(["GET"])
def weather(request, pk):
    records = with_matching_track(Outing.objects.select_related("trail").only(
        "geometry", "walking_start", "trail__track_point_elevations_m",
    ))
    forecast = weather_for(get_object_or_404(records, pk=pk))
    return Response(WeatherSerializer({"status": ("stale" if forecast["stale"] else "fresh") if forecast else "unavailable", "forecast": forecast}).data)


@extend_schema(responses=ElevationProfileSerializer)
@public_json_cache
@api_view(["GET"])
def elevation_profile(request, pk):
    from trails.elevation import elevation_profile as build_profile
    records = with_matching_track(Outing.objects.select_related("trail").only(
        "geometry", "trail__track_point_elevations_m",
    ))
    return Response(ElevationProfileSerializer(build_profile(get_object_or_404(records, pk=pk))).data)

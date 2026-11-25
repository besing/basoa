from decimal import Decimal
from urllib.parse import urlencode
from xml.etree import ElementTree as ET

from django.contrib.gis.db.models.functions import Distance
from django.contrib.gis.measure import D
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import content_disposition_header
from django.utils.text import slugify
from django.views.decorators.http import require_safe

from .forms import NearbySearchForm
from .models import AccessNotice, Outing
from .weather import weather_for


def active_notices():
    today = timezone.localdate()
    return AccessNotice.objects.filter(starts_on__lte=today).filter(
        Q(ends_on__isnull=True) | Q(ends_on__gte=today)
    )


@require_safe
def home(request):
    form = NearbySearchForm({"origin": "Bilbao", "radius": 50, **request.GET.dict()})
    outings = Outing.objects.none()
    if form.is_valid():
        origin = form.origin_point()
        outings = (
            Outing.objects.select_related("trail")
            .defer("trail__geometry", "trail__track_point_elevations_m")
            .exclude(trail__in=active_notices().values("trail"))
            .filter(walking_start__dwithin=(origin, D(km=form.cleaned_data["radius"])))
            .annotate(origin_distance=Distance("walking_start", origin, spheroid=True))
            .order_by("origin_distance", "pk")
        )
    page = Paginator(outings, 25).get_page(request.GET.get("page"))
    outings = list(page)
    map_data = {
        "outings": [
            {
                **outing_map_data(outing),
                "name": outing.name,
                "code": outing.trail.route_code,
                "url": reverse("outing-detail", args=[outing.pk]),
            }
            for outing in outings
        ]
    }
    return render(request, "trails/home.html", {
        "form": form, "outings": outings, "page": page, "map_data": map_data,
    })


def outing_map_data(outing):
    return {
        "track": {"type": "MultiLineString", "coordinates": outing.geometry.coords},
        "start": list(outing.walking_start.coords),
    }


def get_outing(pk):
    return get_object_or_404(Outing.objects.select_related("trail__start_province"), pk=pk)


@require_safe
def detail(request, pk):
    outing = get_outing(pk)
    destination = outing.walking_start
    maps_parameters = urlencode({
        "api": 1, "destination": f"{destination.y},{destination.x}",
        "travelmode": "driving",
    })
    use_track_elevation = outing.geometry == outing.trail.geometry
    elevation = {
        "ascent": outing.trail.track_ascent_m if use_track_elevation else outing.ascent_m,
        "descent": outing.trail.track_descent_m if use_track_elevation else outing.descent_m,
        "low": outing.trail.track_elevation_min_m if use_track_elevation else outing.elevation_min_m,
        "high": outing.trail.track_elevation_max_m if use_track_elevation else outing.elevation_max_m,
        "source": outing.elevation_source,
    }
    if use_track_elevation:
        elevation["source"] = outing.trail.source_url if elevation["ascent"] is not None else ""
    return render(request, "trails/detail.html", {
        "outing": outing,
        "elevation": elevation,
        "forecast": weather_for(outing),
        "maps_url": f"https://www.google.com/maps/dir/?{maps_parameters}",
        "osm_url": f"https://www.openstreetmap.org/?mlat={outing.walking_start.y}&mlon={outing.walking_start.x}#map=16/{outing.walking_start.y}/{outing.walking_start.x}",
        "loop": len(outing.geometry) == 1 and outing.geometry[0].closed,
        "distance_km": outing.walking_length_m / 1000,
        "notices": list(active_notices().filter(trail=outing.trail)),
        "map_data": outing_map_data(outing),
    })


@require_safe
def gpx(request, pk):
    outing = get_outing(pk)
    if active_notices().filter(trail=outing.trail).exists():
        raise Http404("The trail has an active access notice.")
    root = ET.Element("gpx", {
        "xmlns": "http://www.topografix.com/GPX/1/1", "version": "1.1", "creator": "Weekend Hikes",
    })
    metadata = ET.SubElement(root, "metadata")
    ET.SubElement(metadata, "name").text = outing.name
    ET.SubElement(metadata, "desc").text = outing.trail.attribution
    ET.SubElement(metadata, "link", {"href": outing.trail.source_url})
    track = ET.SubElement(root, "trk")
    ET.SubElement(track, "name").text = outing.name
    elevations = outing.trail.track_point_elevations_m if outing.geometry == outing.trail.geometry else []
    for index, line in enumerate(outing.geometry):
        segment = ET.SubElement(track, "trkseg")
        heights = elevations[index] if index < len(elevations) else []
        for point_index, (lon, lat) in enumerate(line.coords):
            point = ET.SubElement(segment, "trkpt", {"lat": str(lat), "lon": str(lon)})
            if len(heights) == len(line):
                ET.SubElement(point, "ele").text = format(Decimal(str(heights[point_index])), "f")
    response = HttpResponse(ET.tostring(root, encoding="utf-8", xml_declaration=True),
                            content_type="application/gpx+xml")
    filename = f"{slugify(outing.name) or 'hike'}.gpx"
    response["Content-Disposition"] = content_disposition_header(True, filename)
    return response

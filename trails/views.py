from decimal import Decimal
from xml.etree import ElementTree as ET
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils.http import content_disposition_header
from django.utils.text import slugify
from django.views.decorators.http import require_safe
from .models import Outing
from .services import active_notices


def get_outing(pk):
    return get_object_or_404(Outing.objects.select_related("trail"), pk=pk)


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

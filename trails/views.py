from decimal import Decimal
from xml.etree import ElementTree as ET
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils.http import content_disposition_header
from django.utils.text import slugify
from django.views.decorators.http import require_safe
from .elevation_data import elevation_attribution
from .models import Outing
from .services import active_notices, outing_matches_track, with_matching_track


def get_outing(pk):
    records = with_matching_track(Outing.objects.select_related("trail").only(
        "name", "geometry", "elevation_source", "trail__source_url",
        "trail__attribution", "trail__track_point_elevations_m",
    ))
    return get_object_or_404(records, pk=pk)


@require_safe
def gpx(request, pk):
    outing = get_outing(pk)
    if active_notices().filter(trail=outing.trail).exists():
        raise Http404("The trail has an active access notice.")
    root = ET.Element("gpx", {
        "xmlns": "http://www.topografix.com/GPX/1/1", "version": "1.1", "creator": "Basoa",
    })
    metadata = ET.SubElement(root, "metadata")
    ET.SubElement(metadata, "name").text = outing.name
    elevations = outing.trail.track_point_elevations_m if outing_matches_track(outing) else []
    credits = [(outing.trail.source_url, outing.trail.attribution)]
    credits.extend(outing.trail.equivalent_sources.values_list("source_url", "attribution"))
    if elevations and (attribution := elevation_attribution(outing.elevation_source)):
        credits.append((outing.elevation_source, attribution))
    ET.SubElement(metadata, "desc").text = "\n".join(credit for _, credit in credits)
    for url, credit in credits:
        link = ET.SubElement(metadata, "link", {"href": url})
        ET.SubElement(link, "text").text = credit
    if any("CC BY 4.0" in credit or "CC-BY 4.0" in credit for _, credit in credits):
        ET.SubElement(metadata, "link", {"href": "https://creativecommons.org/licenses/by/4.0/"})
    track = ET.SubElement(root, "trk")
    ET.SubElement(track, "name").text = outing.name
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

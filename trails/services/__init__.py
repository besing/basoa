from django.db.models import Q
from django.utils import timezone
from trails.models import AccessNotice

def active_notices():
    today = timezone.localdate()
    return AccessNotice.objects.filter(starts_on__lte=today).filter(
        Q(ends_on__isnull=True) | Q(ends_on__gte=today)
    )


def outing_elevation(outing):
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
    return elevation

def nearby_outings(origin, radius_km):
    from django.contrib.gis.db.models.functions import Distance
    from django.contrib.gis.measure import D
    from trails.models import Outing

    return (
        Outing.objects.select_related("trail__start_province")
        .defer("trail__geometry", "trail__track_point_elevations_m")
        .exclude(trail__in=active_notices().values("trail"))
        .filter(walking_start__dwithin=(origin, D(km=radius_km)))
        .annotate(origin_distance=Distance("walking_start", origin, spheroid=True))
        .order_by("origin_distance", "pk")
    )

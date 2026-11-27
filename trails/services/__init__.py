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

def nearby_outings(origin, radius_km, circular_only=False):
    from django.contrib.gis.db.models.functions import Distance
    from django.db.models import Prefetch, Case, When, Value, CharField, Func
    from datetime import timedelta
    from django.contrib.gis.db.models import MultiLineStringField
    from django.contrib.gis.measure import D
    from trails.models import Outing

    records = (Outing.objects.select_related("trail__start_province")
        .defer("trail__geometry", "trail__track_point_elevations_m", "trail__start_province__boundary")
        .prefetch_related(Prefetch("trail__access_notices", queryset=active_notices(), to_attr="current_notices"))
        .alias(search_track=Func("geometry", template="(%(expressions)s)::geography", output_field=MultiLineStringField(srid=4326, geography=True)))
        .filter(search_track__dwithin=(origin, D(km=radius_km)))
        .annotate(weather_status=Case(
            When(forecast__isnull=True, then=Value('Weather not loaded')),
            When(forecast__fetched_at__isnull=True, then=Value('Weather unavailable')),
            When(forecast__fetched_at__lt=timezone.now()-timedelta(hours=3), then=Value('Weather outdated')),
            default=Value('Weather cached'), output_field=CharField()),
            origin_distance=Distance("walking_start", origin, spheroid=True),
                  route_distance=Distance("search_track", origin, spheroid=True))
        .order_by("route_distance", "pk"))
    if circular_only:
        records = records.filter(route_shape="circular")
    return records

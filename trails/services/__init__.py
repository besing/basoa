import re
import unicodedata

from django.db.models import BooleanField, F, Func, Q
from django.utils import timezone
from trails.models import AccessNotice
from trails.elevation_data import elevation_attribution, track_elevation_summary

NETWORK_SEARCH_TERMS = {
    "CN": {"camino natural", "caminos naturales"},
    "VV": {"via verde", "vias verdes"},
    "CS": {"camino de santiago", "caminos de santiago"},
    "CD": {"camino del cid"},
    "CG": {"camino a guadalupe", "caminos a guadalupe"},
    "PN": {"parque nacional", "parques nacionales"},
}


def with_equivalent_sources(records):
    from django.db.models import Prefetch
    from trails.models import Trail

    sources = Trail.objects.only(
        "equivalent_to_id", "source_id", "category", "name", "source_url", "attribution",
    ).order_by("category", "source_id")
    return records.prefetch_related(Prefetch("trail__equivalent_sources", queryset=sources))


def outing_networks(outing):
    categories = [outing.trail.category, *(source.category for source in outing.trail.equivalent_sources.all())]
    return [category for category in NETWORK_SEARCH_TERMS if category in categories]


def outing_name(outing):
    from trails.catalogue import display_name

    names = [display_name(outing.name)]
    for source in outing.trail.equivalent_sources.all():
        name = display_name(source.name)
        if name.casefold() not in {existing.casefold() for existing in names}:
            names.append(name)
    return " · ".join(names)


def active_notices():
    today = timezone.localdate()
    return AccessNotice.objects.filter(starts_on__lte=today).filter(
        Q(ends_on__isnull=True) | Q(ends_on__gte=today)
    )


def with_matching_track(records):
    # PostGIS geometry equality compares coordinates and their order. Compute
    # it in the database so metadata requests need not download either track.
    return records.annotate(geometry_matches_trail=Func(
        F("geometry"), F("trail__geometry"), arg_joiner=" = ",
        template="(%(expressions)s)", output_field=BooleanField(),
    ))


def outing_matches_track(outing):
    if hasattr(outing, "geometry_matches_trail"):
        return outing.geometry_matches_trail
    return outing.geometry == outing.trail.geometry


def outing_elevation(outing):
    use_track_elevation = outing_matches_track(outing)
    ascent, descent, low, high = track_elevation_summary(outing.trail)
    elevation = {
        "ascent": ascent if use_track_elevation else outing.ascent_m,
        "descent": descent if use_track_elevation else outing.descent_m,
        "low": low if use_track_elevation else outing.elevation_min_m,
        "high": high if use_track_elevation else outing.elevation_max_m,
        "source": outing.elevation_source,
    }
    if use_track_elevation:
        source = outing.elevation_source
        if not elevation_attribution(source):
            source = outing.trail.source_url
        elevation["source"] = source if elevation["ascent"] is not None else ""
    elevation["source_attribution"] = elevation_attribution(elevation["source"])
    return elevation

def nearby_outings(origin, radius_km, circular_only=False, trail_query=""):
    from django.contrib.gis.db.models.functions import Distance
    from django.db.models import Prefetch, Case, When, Value, CharField, Func, Exists, OuterRef
    from datetime import timedelta
    from django.contrib.gis.db.models import MultiLineStringField
    from django.contrib.gis.measure import D
    from trails.models import Outing, Trail

    records = (Outing.objects.select_related("trail__start_province")
        .defer("trail__geometry", "trail__track_point_elevations_m", "trail__start_province__boundary")
        .prefetch_related(Prefetch("trail__access_notices", queryset=active_notices(), to_attr="current_notices"))
        .alias(search_track=Func("geometry", template="(%(expressions)s)::geography", output_field=MultiLineStringField(srid=4326, geography=True)))
        .annotate(weather_status=Case(
            When(forecast__isnull=True, then=Value('Weather not loaded')),
            When(forecast__fetched_at__isnull=True, then=Value('Weather unavailable')),
            When(forecast__fetched_at__lt=timezone.now()-timedelta(hours=3), then=Value('Weather outdated')),
            default=Value('Weather cached'), output_field=CharField())))
    if origin is not None:
        records = records.annotate(
            origin_distance=Distance("walking_start", origin, spheroid=True),
            route_distance=Distance("search_track", origin, spheroid=True),
        ).order_by("route_distance", "pk")
    if trail_query:
        from django.db.models.functions import Lower
        compact = re.sub(r'[^a-z0-9]', '', re.sub(r'(?<!\d)0+(?=\d)', '', trail_query.lower()))
        records = records.alias(search_code=Func(Lower('trail__route_code'), function='REGEXP_REPLACE',
                                                 template="REGEXP_REPLACE(%(expressions)s, '[^a-z0-9]', '', 'g')"))
        match = Q(name__icontains=trail_query) | Q(trail__name__icontains=trail_query) | Q(trail__source_id__icontains=trail_query)
        alias_match = Q(name__icontains=trail_query) | Q(source_id__icontains=trail_query)
        folded = unicodedata.normalize("NFKD", trail_query.casefold()).encode("ascii", "ignore").decode()
        network_query = " ".join(folded.split())
        network_codes = [
            code for code, terms in NETWORK_SEARCH_TERMS.items() if network_query in terms
        ]
        if network_codes:
            alias_match |= Q(category__in=network_codes)
            match |= Q(trail__category__in=network_codes)
        match |= Q(Exists(Trail.objects.filter(equivalent_to=OuterRef("trail_id")).filter(alias_match)))
        if compact:
            match |= Q(search_code__contains=compact)
        records = records.filter(match)
    elif origin is not None:
        records = records.filter(search_track__dwithin=(origin, D(km=radius_km)))
    if circular_only:
        records = records.filter(route_shape="circular")
    return records

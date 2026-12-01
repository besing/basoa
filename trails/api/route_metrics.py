from django.db.models import Case, F, IntegerField, Value, When


def _route_ascent():
    return Case(
        When(
            trail__track_ascent_m=0,
            trail__track_descent_m=0,
            trail__track_elevation_min_m=0,
            trail__track_elevation_max_m=0,
            then=Value(None),
        ),
        default=F("trail__track_ascent_m"),
        output_field=IntegerField(),
    )


def filter_route_metrics(records, values):
    records = records.alias(sort_ascent=_route_ascent())
    limits = {}
    for bound, lookup in (("min", "gte"), ("max", "lte")):
        distance = values.get(f"{bound}_distance_km")
        ascent = values.get(f"{bound}_ascent_m")
        if distance is not None:
            limits[f"walking_length_m__{lookup}"] = int(distance * 1000)
        if ascent is not None:
            limits[f"sort_ascent__{lookup}"] = ascent
    return records.filter(**limits)

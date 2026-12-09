from django.contrib.gis.db import models


class Trail(models.Model):
    """A publisher's route, stage or variant, identified by its full source ID."""

    class Category(models.TextChoices):
        GR = "GR", "Gran Recorrido"
        PR = "PR", "Pequeño Recorrido"
        SL = "SL", "Sendero Local"
        CN = "CN", "Camino Natural"
        VV = "VV", "Vía Verde"
        CS = "CS", "Camino de Santiago"
        CD = "CD", "Camino del Cid"
        CG = "CG", "Caminos a Guadalupe"
        PN = "PN", "Parque Nacional"

    source_id = models.CharField(max_length=100, unique=True)
    equivalent_to = models.ForeignKey(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="equivalent_sources",
    )
    walking_use = models.CharField(max_length=12, blank=True)
    suitability_url = models.URLField(blank=True)
    published_surface = models.CharField(max_length=200, blank=True)
    name = models.CharField(max_length=300)
    route_code = models.CharField(max_length=30, blank=True, db_index=True)
    start_province = models.ForeignKey(
        "Province", on_delete=models.SET_NULL, null=True, blank=True, related_name="starting_trails",
    )
    category = models.CharField(max_length=2, choices=Category)
    geometry = models.MultiLineStringField(srid=4326)
    published_length_m = models.PositiveIntegerField(null=True, blank=True)
    track_ascent_m = models.PositiveIntegerField(null=True, blank=True)
    track_descent_m = models.PositiveIntegerField(null=True, blank=True)
    track_elevation_min_m = models.IntegerField(null=True, blank=True)
    track_elevation_max_m = models.IntegerField(null=True, blank=True)
    track_point_elevations_m = models.JSONField(default=list, blank=True)
    source_url = models.URLField()
    source_date = models.DateField(null=True, blank=True)
    attribution = models.CharField(max_length=250)

    def __str__(self):
        return self.name


class Outing(models.Model):
    photos = models.JSONField(default=list, blank=True)
    public_transport = models.JSONField(default=dict, blank=True)
    route_shape = models.CharField(max_length=12, default="unknown")
    quality_flags = models.JSONField(default=list, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["trail"], name="one_outing_per_trail")]

    trail = models.ForeignKey(Trail, on_delete=models.PROTECT, related_name="outings")
    name = models.CharField(max_length=300)
    geometry = models.MultiLineStringField(srid=4326)
    walking_start = models.PointField(srid=4326, geography=True)
    parking = models.PointField(srid=4326, geography=True, null=True, blank=True)
    parking_source = models.URLField(blank=True)
    walking_length_m = models.PositiveIntegerField()
    ascent_m = models.PositiveIntegerField(null=True, blank=True)
    descent_m = models.PositiveIntegerField(null=True, blank=True)
    return_plan = models.TextField()
    difficulty = models.CharField(max_length=100, blank=True)
    surface = models.CharField(max_length=200, blank=True)
    elevation_min_m = models.IntegerField(null=True, blank=True)
    elevation_max_m = models.IntegerField(null=True, blank=True)
    elevation_source = models.URLField(blank=True)
    description = models.TextField(blank=True)
    duration_label = models.CharField(max_length=100, blank=True)
    guide_url = models.URLField(blank=True)
    registry_url = models.URLField(blank=True)

    @property
    def walking_length_km(self):
        return self.walking_length_m / 1000

    def __str__(self):
        return self.name


class AccessNotice(models.Model):
    trail = models.ForeignKey(Trail, on_delete=models.PROTECT, related_name="access_notices")
    affected_segment = models.CharField(max_length=300, blank=True)
    authority = models.CharField(max_length=200)
    source_url = models.URLField()
    summary = models.TextField()
    starts_on = models.DateField()
    ends_on = models.DateField(null=True, blank=True, help_text="Last affected day, if known.")
    checked_on = models.DateField()


class Province(models.Model):
    code = models.CharField(max_length=3, primary_key=True)
    name = models.CharField(max_length=100)
    community_code = models.CharField(max_length=3)
    community = models.CharField(max_length=100)
    boundary = models.MultiPolygonField(srid=4326)


class ForecastSnapshot(models.Model):
    outing = models.OneToOneField(Outing, on_delete=models.CASCADE, related_name="forecast")
    longitude = models.FloatField()
    latitude = models.FloatField()
    timezone_name = models.CharField(max_length=64)
    days = models.JSONField(default=list)
    locations = models.JSONField(default=list)
    forecasts = models.JSONField(default=list)
    fetched_at = models.DateTimeField(null=True)
    attempted_at = models.DateTimeField()


class Location(models.Model):
    id = models.CharField(primary_key=True, max_length=100)
    name = models.CharField(max_length=300)
    province = models.ForeignKey(Province, on_delete=models.PROTECT)
    point = models.PointField(srid=4326)


class GeocodeBudget(models.Model):
    key = models.CharField(max_length=40, primary_key=True)
    counters = models.JSONField(default=dict)


class TransportCatalogue(models.Model):
    """One active, country-independent transport snapshot manifest."""
    id = models.CharField(max_length=30, primary_key=True, default='active')
    metadata = models.JSONField(default=dict)

from math import isfinite
from rest_framework import serializers


class SearchSerializer(serializers.Serializer):
    trail_query = serializers.CharField(required=False, min_length=2, max_length=120)
    location = serializers.CharField(required=False)
    circular_only = serializers.BooleanField(default=False)
    public_transport_only = serializers.BooleanField(default=False)
    lat = serializers.FloatField(min_value=-90, max_value=90, required=False)
    lon = serializers.FloatField(min_value=-180, max_value=180, required=False)
    nationwide = serializers.BooleanField(default=False)
    radius_km = serializers.IntegerField(default=30, min_value=0, max_value=200)
    min_distance_km = serializers.DecimalField(max_digits=9, decimal_places=3, min_value=0, required=False)
    max_distance_km = serializers.DecimalField(max_digits=9, decimal_places=3, min_value=0, required=False)
    min_ascent_m = serializers.IntegerField(min_value=0, required=False)
    max_ascent_m = serializers.IntegerField(min_value=0, required=False)
    sort = serializers.ChoiceField(choices=['proximity', 'distance', 'ascent', 'name'], default='proximity')
    order = serializers.ChoiceField(choices=['asc', 'desc'], default='asc')
    page = serializers.IntegerField(default=1, min_value=1)
    include = serializers.ChoiceField(choices=["geometry", "map"], required=False)

    def validate(self, values):
        from trails.models import Location
        if values.get('location'):
            if 'lat' in values or 'lon' in values:
                raise serializers.ValidationError('Choose a location or coordinates, not both.')
            try:
                place = Location.objects.get(pk=values['location'])
            except Location.DoesNotExist:
                raise serializers.ValidationError({'location': 'Unknown location.'})
            values['lat'], values['lon'] = place.point.y, place.point.x
        if values['nationwide']:
            if 'lat' in values or 'lon' in values:
                raise serializers.ValidationError('Nationwide searches do not take a location.')
            if values['sort'] == 'proximity':
                values['sort'] = 'name'
        elif 'lat' not in values or 'lon' not in values:
            raise serializers.ValidationError('Latitude and longitude are required together.')
        for field in ("lat", "lon"):
            if field in values and not isfinite(values[field]):
                raise serializers.ValidationError({field: "Enter a finite coordinate."})
        for metric in ("distance_km", "ascent_m"):
            minimum = values.get(f"min_{metric}")
            maximum = values.get(f"max_{metric}")
            if minimum is not None and maximum is not None and minimum > maximum:
                raise serializers.ValidationError({f"max_{metric}": "Maximum must be at least the minimum."})
        return values


class OutingSerializer(serializers.Serializer):
    public_transport = serializers.DictField()
    id = serializers.IntegerField()
    name = serializers.CharField()
    route_code = serializers.CharField()
    category = serializers.CharField()
    source_id = serializers.CharField()
    networks = serializers.ListField(child=serializers.CharField())
    ascent_m = serializers.IntegerField(allow_null=True)
    descent_m = serializers.IntegerField(allow_null=True)
    walking_distance_m = serializers.IntegerField()
    route_distance_m = serializers.FloatField(allow_null=True)
    route_shape = serializers.CharField()
    weather_status = serializers.CharField()
    quality_flags = serializers.ListField(child=serializers.CharField())
    notices = serializers.ListField(child=serializers.DictField())
    origin_distance_m = serializers.FloatField(allow_null=True)
    trailhead = serializers.DictField()
    province = serializers.CharField(allow_null=True)
    community = serializers.CharField(allow_null=True)
    geometry = serializers.DictField(required=False)


class OriginSerializer(serializers.Serializer):
    name = serializers.CharField()
    latitude = serializers.FloatField()
    longitude = serializers.FloatField()


class MapOutingSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    route_code = serializers.CharField()
    category = serializers.CharField()
    networks = serializers.ListField(child=serializers.CharField())
    route_shape = serializers.CharField()
    walking_distance_m = serializers.IntegerField()
    ascent_m = serializers.IntegerField(allow_null=True)
    descent_m = serializers.IntegerField(allow_null=True)
    notices = serializers.ListField(child=serializers.DictField())
    trailhead = serializers.DictField()
    geometry = serializers.DictField()


class SearchResponseSerializer(serializers.Serializer):
    transport_data = serializers.DictField()
    count = serializers.IntegerField()
    page = serializers.IntegerField()
    pages = serializers.IntegerField()
    parameters = SearchSerializer()
    next_page = serializers.IntegerField(allow_null=True)
    previous_page = serializers.IntegerField(allow_null=True)
    results = OutingSerializer(many=True)
    map_results = MapOutingSerializer(many=True, required=False)


class OutingPhotoSerializer(serializers.Serializer):
    url = serializers.URLField()
    source_url = serializers.URLField()
    caption = serializers.CharField()
    author = serializers.CharField()
    license = serializers.CharField()
    license_url = serializers.URLField(allow_blank=True)
    capture_date = serializers.CharField(allow_blank=True)
    width = serializers.IntegerField()
    height = serializers.IntegerField()


class DetailSerializer(OutingSerializer):
    photos = OutingPhotoSerializer(many=True)
    circular = serializers.BooleanField()
    elevation = serializers.DictField()
    difficulty = serializers.CharField(allow_null=True)
    surface = serializers.CharField(allow_null=True)
    walking_use = serializers.CharField(allow_null=True)
    duration = serializers.CharField(allow_null=True)
    notices = serializers.ListField(child=serializers.DictField())
    source = serializers.DictField()
    additional_sources = serializers.ListField(child=serializers.DictField())
    maps_url = serializers.CharField()
    osm_url = serializers.CharField()
    gpx_url = serializers.CharField()


class TrackSerializer(serializers.Serializer):
    type = serializers.ChoiceField(choices=["MultiLineString"])
    coordinates = serializers.ListField()


class WeatherSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["fresh", "stale", "unavailable"])
    forecast = serializers.DictField(allow_null=True)


class LocationSerializer(serializers.Serializer):
    id = serializers.CharField()
    name = serializers.CharField()
    province = serializers.CharField()
    community = serializers.CharField()
    latitude = serializers.FloatField()
    longitude = serializers.FloatField()
    label = serializers.CharField()


class LocationResultsSerializer(serializers.Serializer):
    results = LocationSerializer(many=True)
    attribution = serializers.CharField()


class LocationQuerySerializer(serializers.Serializer):
    q = serializers.CharField(min_length=2, max_length=120)


class ReverseLocationSerializer(serializers.Serializer):
    latitude = serializers.FloatField(min_value=-90, max_value=90)
    longitude = serializers.FloatField(min_value=-180, max_value=180)


class ElevationPointSerializer(serializers.Serializer):
    distance_m = serializers.FloatField()
    elevation_m = serializers.FloatField()
    longitude = serializers.FloatField()
    latitude = serializers.FloatField()


class ElevationProfileSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=['available', 'unavailable'])
    distance_m = serializers.FloatField()
    segments = serializers.ListField(child=ElevationPointSerializer(many=True))

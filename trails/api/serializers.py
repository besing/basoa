from math import isfinite
from rest_framework import serializers


class SearchSerializer(serializers.Serializer):
    lat = serializers.FloatField(min_value=-90, max_value=90)
    lon = serializers.FloatField(min_value=-180, max_value=180)
    radius_km = serializers.IntegerField(default=50, min_value=1, max_value=200)
    page = serializers.IntegerField(default=1, min_value=1)
    include = serializers.ChoiceField(choices=["geometry"], required=False)

    def validate(self, values):
        for field in ("lat", "lon"):
            if not isfinite(values[field]):
                raise serializers.ValidationError({field: "Enter a finite coordinate."})
        return values


class OutingSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    route_code = serializers.CharField()
    walking_distance_m = serializers.IntegerField()
    origin_distance_m = serializers.FloatField(allow_null=True)
    trailhead = serializers.DictField()
    province = serializers.CharField(allow_null=True)
    community = serializers.CharField(allow_null=True)
    geometry = serializers.DictField(required=False)


class OriginSerializer(serializers.Serializer):
    name = serializers.CharField()
    latitude = serializers.FloatField()
    longitude = serializers.FloatField()


class SearchResponseSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    page = serializers.IntegerField()
    pages = serializers.IntegerField()
    parameters = SearchSerializer()
    next_page = serializers.IntegerField(allow_null=True)
    previous_page = serializers.IntegerField(allow_null=True)
    results = OutingSerializer(many=True)


class DetailSerializer(OutingSerializer):
    circular = serializers.BooleanField()
    elevation = serializers.DictField()
    difficulty = serializers.CharField(allow_null=True)
    surface = serializers.CharField(allow_null=True)
    duration = serializers.CharField(allow_null=True)
    notices = serializers.ListField(child=serializers.DictField())
    source = serializers.DictField()
    maps_url = serializers.CharField()
    osm_url = serializers.CharField()
    gpx_url = serializers.CharField()


class TrackSerializer(serializers.Serializer):
    type = serializers.ChoiceField(choices=["MultiLineString"])
    coordinates = serializers.ListField()


class WeatherSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["fresh", "stale", "unavailable"])
    forecast = serializers.DictField(allow_null=True)

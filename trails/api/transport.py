"""Map overlay for the same complete, filtered outing set as the overview."""
from django.contrib.gis.geos import Point
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import serializers
from trails.api.serializers import SearchSerializer
from trails.transport.grouping import station_features
from trails.services import nearby_outings
from trails.transport.presentation import with_transport_hash, filter_transport, outing_transport, catalogue_status


class TransportMapSerializer(serializers.Serializer):
    type = serializers.ChoiceField(choices=['FeatureCollection'])
    features = serializers.ListField(child=serializers.DictField())
    transport_data = serializers.DictField()


@extend_schema(parameters=[SearchSerializer], responses=TransportMapSerializer)
@api_view(['GET'])
def stops(request):
    query = SearchSerializer(data=request.query_params)
    query.is_valid(raise_exception=True)
    values = query.validated_data
    records = with_transport_hash(nearby_outings(Point(values['lon'], values['lat'], srid=4326),
                                               values['radius_km'], values['circular_only'], values.get('trail_query', '')))
    if values['public_transport_only']:
        records = filter_transport(records)
    records = records.select_related(None).prefetch_related(None).only('pk', 'public_transport')
    features = station_features((outing.pk, outing_transport(outing, detail=True)) for outing in records.iterator(chunk_size=100))
    return Response(dict(type='FeatureCollection', features=features, transport_data=catalogue_status()))

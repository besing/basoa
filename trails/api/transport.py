from .cache import public_json_cache
from .route_metrics import filter_route_metrics
"""Map overlay for the same complete, filtered outing set as the overview."""
from django.contrib.gis.geos import Point, Polygon
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError
from rest_framework import serializers
from trails.api.serializers import SearchSerializer
from trails.transport.grouping import station_features
from trails.services import nearby_outings
from trails.transport.presentation import with_transport_hash, filter_transport, outing_transport, catalogue_status


class TransportMapSerializer(serializers.Serializer):
    type = serializers.ChoiceField(choices=['FeatureCollection'])
    features = serializers.ListField(child=serializers.DictField())
    transport_data = serializers.DictField()
    websites = serializers.DictField(child=serializers.DictField())


@extend_schema(parameters=[SearchSerializer], responses=TransportMapSerializer)
@public_json_cache
@api_view(['GET'])
def stops(request):
    query = SearchSerializer(data=request.query_params)
    query.is_valid(raise_exception=True)
    values = query.validated_data
    origin = None if values['nationwide'] else Point(values['lon'], values['lat'], srid=4326)
    records = with_transport_hash(nearby_outings(origin,
                                               values['radius_km'], values['circular_only'], values.get('trail_query', '')))
    if values['public_transport_only']:
        records = filter_transport(records)
    records = filter_route_metrics(records, values)
    bounds = None
    if 'bounds' in request.query_params:
        try:
            west, south, east, north = (
                float(value) for value in request.query_params['bounds'].split(',')
            )
        except ValueError:
            raise ValidationError({'bounds': 'Expected west,south,east,north.'})
        if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
            raise ValidationError({'bounds': 'Invalid map bounds.'})
        bounds = west, south, east, north
        # Include nearby routes whose associated stops may sit outside their geometry.
        area = Polygon.from_bbox((west - .1, south - .1, east + .1, north + .1))
        area.srid = 4326
        records = records.filter(geometry__intersects=area)
    records = records.select_related(None).prefetch_related(None).only('pk', 'public_transport')
    features = station_features((outing.pk, outing_transport(outing, detail=True)) for outing in records.iterator(chunk_size=100))
    if bounds is not None:
        features = [
            feature for feature in features
            if west <= feature['geometry']['coordinates'][0] <= east
            and south <= feature['geometry']['coordinates'][1] <= north
        ]
    # Lookup by full website record, preserving distinct operator/source metadata.
    import json
    websites, identities = {}, {}
    for feature in features:
        properties = feature['properties']
        properties.pop('members', None)
        references = []
        for website in properties.pop('websites', []):
            identity = json.dumps(website, sort_keys=True)
            if identity not in identities:
                key = str(len(identities))
                identities[identity] = key
                websites[key] = website
            references.append(identities[identity])
        properties['website_ids'] = references
    return Response(dict(type='FeatureCollection', features=features, websites=websites, transport_data=catalogue_status()))

import hashlib
import json
import os
from math import isfinite
from urllib.parse import urlencode
from urllib.request import urlopen
from urllib.error import URLError
from django.contrib.gis.geos import Point
from django.http import JsonResponse
from django.views.decorators.csrf import ensure_csrf_cookie, csrf_protect
from trails.models import Location, Province, GeocodeBudget
from rest_framework.decorators import api_view
from drf_spectacular.utils import extend_schema
from .serializers import LocationSerializer, LocationResultsSerializer, LocationQuerySerializer, ReverseLocationSerializer
from django.db import transaction
from django.utils import timezone

class RateLimited(Exception):
    pass


ATTRIBUTION = 'Powered by Geoapify · © OpenStreetMap contributors'


def present(place):
    return dict(id=place.pk, name=place.name, province=place.province.name,
        community=place.province.community, latitude=place.point.y, longitude=place.point.x,
        label=' · '.join(dict.fromkeys([place.name, place.province.name])))


def provider(endpoint, params):
    key = os.environ.get('GEOAPIFY_API_KEY')
    if not key:
        raise ValueError('Location search is not configured.')
    token = 'cache:' + hashlib.sha256(json.dumps([endpoint, params], sort_keys=True).encode()).hexdigest()[:32]
    cached = GeocodeBudget.objects.filter(pk=token).first()
    if cached and cached.counters.get('expires', 0) > timezone.now().timestamp():
        return cached.counters['results']
    with transaction.atomic():
        budget, _ = GeocodeBudget.objects.get_or_create(key='geoapify')
        budget = GeocodeBudget.objects.select_for_update().get(pk=budget.pk)
        counts = budget.counters
        now = timezone.now()
        day, second = now.strftime('%Y-%m-%d'), int(now.timestamp())
        daily = counts.get('daily', 0) if counts.get('day') == day else 0
        burst = counts.get('burst', 0) if counts.get('second') == second else 0
        if daily >= 2500 or burst >= 4:
            raise RateLimited()
        budget.counters = dict(day=day, second=second, daily=daily+1, burst=burst+1)
        budget.save(update_fields=['counters'])
    with urlopen('https://api.geoapify.com/v1/geocode/' + endpoint + '?' + urlencode({**params, 'format': 'json', 'apiKey': key}), timeout=4) as response:
        result = json.load(response).get('results', [])
    GeocodeBudget.objects.update_or_create(pk=token, defaults={'counters': {'expires': timezone.now().timestamp()+86400, 'results': result}})
    return result


def normalize(row):
    if row.get('country_code', '').lower() != 'es':
        return None
    lon, lat = float(row['lon']), float(row['lat'])
    if not isfinite(lon) or not isfinite(lat):
        return None
    point = Point(lon, lat, srid=4326)
    provinces = list(Province.objects.filter(boundary__covers=point)[:2])
    if len(provinces) != 1:
        return None
    name = row.get('city') or row.get('name')
    if not name:
        return None
    identifier = row.get('place_id') or f'{name}:{lon}:{lat}'
    pk = 'geo-' + hashlib.sha256(identifier.encode()).hexdigest()[:40]
    place, _ = Location.objects.update_or_create(pk=pk, defaults=dict(name=name[:300], point=point, province=provinces[0]))
    return present(place)


@extend_schema(operation_id="search_locations", parameters=[LocationQuerySerializer], responses=LocationResultsSerializer)
@api_view(["GET"])
@ensure_csrf_cookie
def search(request):
    q = request.GET.get('q', '').strip()
    if not 2 <= len(q) <= 120:
        return JsonResponse({'results': [], 'attribution': ATTRIBUTION})
    try:
        rows = provider('autocomplete', dict(text=q, type='city', filter='countrycode:es', lang='es', limit=6))
        results = {p['label']: p for row in rows if row.get('result_type') not in {'country','state','county','postcode'} and (p := normalize(row))}
        return JsonResponse({'results': list(results.values()), 'attribution': ATTRIBUTION})
    except RateLimited:
        response = JsonResponse({'detail': 'Location search rate limit reached. Try again later.'}, status=429)
        response['Retry-After'] = '60'
        return response
    except (URLError, TimeoutError, ValueError, KeyError, OSError):
        return JsonResponse({'detail': 'Location search is temporarily unavailable.'}, status=503)


@extend_schema(operation_id="retrieve_location", responses=LocationSerializer)
@api_view(["GET"])
def detail(request, pk):
    place = Location.objects.select_related('province').filter(pk=pk).first()
    if pk == 'bilbao' and place is None:
        province = Province.objects.filter(code='48').first()
        if province:
            place, _ = Location.objects.get_or_create(pk=pk, defaults=dict(name='Bilbao', province=province, point=Point(-2.935, 43.263, srid=4326)))
    return JsonResponse(present(place) if place else {'detail': 'Unknown location.'}, status=200 if place else 404)


@extend_schema(operation_id="reverse_location", request=ReverseLocationSerializer, responses=LocationSerializer)
@api_view(["POST"])
@csrf_protect
def reverse(request):
    try:
        body = json.loads(request.body)
        lat, lon = float(body['latitude']), float(body['longitude'])
        if not isfinite(lat) or not isfinite(lon) or not -90 <= lat <= 90 or not -180 <= lon <= 180:
            raise ValueError()
    except (ValueError, KeyError, TypeError):
        return JsonResponse({'detail': 'Invalid coordinates.'}, status=400)
    if not Province.objects.filter(boundary__covers=Point(lon, lat, srid=4326)).exists():
        return JsonResponse({'detail': 'Choose a location in Spain.'}, status=400)
    try:
        rows = provider('reverse', dict(lat=lat, lon=lon, type='city', lang='es'))
        for row in rows:
            place = normalize(row)
            if place:
                return JsonResponse({**place, 'latitude': lat, 'longitude': lon, 'label': 'Current location · near ' + place['label']})
    except RateLimited:
        response = JsonResponse({'detail': 'Location search rate limit reached. Try again later.'}, status=429)
        response['Retry-After'] = '60'
        return response
    except (URLError, TimeoutError, ValueError, KeyError, OSError):
        pass
    return JsonResponse({'detail': 'Could not resolve your location. Please try again.'}, status=503)

import json
from datetime import date, datetime, timedelta
from math import isfinite
from urllib.parse import urlencode
from urllib.request import urlopen
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import ForecastSnapshot, GeocodeBudget
from .services import outing_matches_track

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
FIELDS = {
    "low": "temperature_2m_min",
    "high": "temperature_2m_max",
    "rain_chance": "precipitation_probability_max",
    "rain_mm": "rain_sum",
    "snow_cm": "snowfall_sum",
    "gusts": "wind_gusts_10m_max",
    "wind": "wind_speed_10m_max",
    "weather_code": "weather_code",
}
FORECAST_DAYS = 14
FRESH_FOR = timedelta(hours=24)
DAILY_LOCATION_LIMIT = 2000
MINUTE_LOCATION_LIMIT = 60


def forecast_locations(outing):
    start = {
        "label": "Trailhead", "longitude": outing.walking_start.x,
        "latitude": outing.walking_start.y, "elevation": None,
    }
    locations = [start]
    profiles = outing.trail.track_point_elevations_m
    if not outing_matches_track(outing) or len(profiles) != len(outing.geometry):
        return locations
    points = []
    for line, heights in zip(outing.geometry, profiles):
        if len(line) != len(heights):
            return locations
        for (lon, lat), height in zip(line.coords, heights):
            if not isinstance(height, (int, float)) or not isfinite(height) or not -200 <= height <= 4000:
                return locations
            points.append((lon, lat, height))
    if not points or not any(point[2] for point in points):
        return locations
    for lon, lat, height in points:
        if (lon, lat) == outing.walking_start.coords:
            start["elevation"] = height
            break
    lon, lat, height = max(points, key=lambda point: point[2])
    locations.append({
        "label": "Highest point on route", "longitude": lon,
        "latitude": lat, "elevation": height,
    })
    return locations


def fetch_forecast(locations):
    parameters = {
        "latitude": ",".join(str(point["latitude"]) for point in locations),
        "longitude": ",".join(str(point["longitude"]) for point in locations),
        "daily": ",".join(FIELDS.values()),
        "timezone": "auto", "timeformat": "unixtime", "forecast_days": FORECAST_DAYS,
        "temperature_unit": "celsius", "wind_speed_unit": "kmh", "precipitation_unit": "mm",
    }
    # An unknown elevation uses the provider's terrain model.
    if all(point["elevation"] is not None for point in locations):
        parameters["elevation"] = ",".join(str(point["elevation"]) for point in locations)
    with urlopen(f"{FORECAST_URL}?{urlencode(parameters)}", timeout=8) as response:
        payload = json.load(response)
    payloads = payload if isinstance(payload, list) else [payload]
    if len(payloads) != len(locations):
        raise ValueError("Expected one forecast for each location.")
    forecasts = []
    for item in payloads:
        zone = ZoneInfo(item["timezone"])
        daily = item["daily"]
        dates = [datetime.fromtimestamp(value, zone).date() for value in daily["time"]]
        if not 1 <= len(dates) <= FORECAST_DAYS or any(b - a != timedelta(days=1) for a, b in zip(dates, dates[1:])):
            raise ValueError("Expected up to fourteen consecutive forecast days.")
        days = [
            {"date": day.isoformat(), **{key: daily[field][i] for key, field in FIELDS.items()}}
            for i, day in enumerate(dates)
        ]
        forecasts.append({
            "timezone": item["timezone"], "elevation": item["elevation"],
            "grid_latitude": item["latitude"], "grid_longitude": item["longitude"],
            "days": days,
        })
    return forecasts


def claim_refresh(snapshot, locations, now):
    cost = len(locations)
    with transaction.atomic():
        budget, _ = GeocodeBudget.objects.select_for_update().get_or_create(key="open-meteo")
        counters = budget.counters
        day = now.date().isoformat()
        minute = int(now.timestamp()) // 60
        daily = counters.get("daily", 0) if counters.get("day") == day else 0
        burst = counters.get("burst", 0) if counters.get("minute") == minute else 0
        if daily + cost > DAILY_LOCATION_LIMIT or burst + cost > MINUTE_LOCATION_LIMIT:
            return False
        claimed = ForecastSnapshot.objects.filter(
            pk=snapshot.pk, attempted_at=snapshot.attempted_at, locations=locations,
        ).update(attempted_at=now)
        if not claimed:
            return False
        budget.counters = dict(day=day, daily=daily + cost, minute=minute, burst=burst + cost)
        budget.save(update_fields=["counters"])
    return True


def weather_for(outing):
    if not settings.OPEN_METEO_ENABLED:
        return None

    locations = forecast_locations(outing)
    longitude, latitude = outing.walking_start.coords
    now = timezone.now()
    snapshot, _ = ForecastSnapshot.objects.get_or_create(
        outing=outing,
        defaults={
            "longitude": longitude, "latitude": latitude,
            "attempted_at": now - FRESH_FOR,
        },
    )
    if snapshot.locations != locations:
        snapshot.locations = locations
        snapshot.longitude = longitude
        snapshot.latitude = latitude
        snapshot.days = []
        snapshot.forecasts = []
        snapshot.fetched_at = None
        snapshot.save(update_fields=[
            "locations", "longitude", "latitude", "days", "forecasts", "fetched_at",
        ])
    stale = snapshot.fetched_at is None or now - snapshot.fetched_at >= FRESH_FOR
    legacy_forecast = any(
        "hours" in forecast or any(
            "weather_code" not in day or "snow_cm" not in day for day in forecast["days"]
        )
        for forecast in snapshot.forecasts
    )
    if (stale or legacy_forecast) and now - snapshot.attempted_at >= FRESH_FOR:
        if claim_refresh(snapshot, locations, now):
            try:
                forecasts = fetch_forecast(locations)
            except (OSError, ValueError, KeyError, TypeError, IndexError, ZoneInfoNotFoundError):
                pass
            else:
                ForecastSnapshot.objects.filter(
                    pk=snapshot.pk, attempted_at=now, locations=locations,
                ).update(
                    timezone_name=forecasts[0]["timezone"], days=forecasts[0]["days"],
                    forecasts=forecasts, fetched_at=now,
                )
        snapshot.refresh_from_db()
    if snapshot.locations != locations or not snapshot.forecasts:
        return None

    displayed = []
    for location, forecast in zip(locations, snapshot.forecasts):
        zone = ZoneInfo(forecast["timezone"])
        today = now.astimezone(zone).date()
        # Older snapshots can still supply daily wind while a refresh is pending.
        legacy_winds = {}
        for hour in forecast.get("hours", []):
            wind = hour.get("wind")
            if wind is not None:
                day = datetime.fromtimestamp(hour["time"], zone).date()
                legacy_winds[day] = max(wind, legacy_winds.get(day, wind))
        days = []
        for row in forecast["days"]:
            day = date.fromisoformat(row["date"])
            if today <= day < today + timedelta(days=FORECAST_DAYS):
                days.append({**row, "date": day, "wind": row.get("wind", legacy_winds.get(day))})
        displayed.append({
            **location, "elevation": location["elevation"] if location["elevation"] is not None else forecast["elevation"],
            "timezone": forecast["timezone"], "days": days,
        })
    if not any(location["days"] for location in displayed):
        return None
    return {
        "locations": displayed, "fetched_at": snapshot.fetched_at,
        "stale": snapshot.fetched_at is None or now - snapshot.fetched_at >= FRESH_FOR,
    }

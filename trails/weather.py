import json
from datetime import date, datetime, timedelta
from math import isfinite
from urllib.parse import urlencode
from urllib.request import urlopen
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.conf import settings
from django.utils import timezone

from .models import ForecastSnapshot

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
FIELDS = {
    "low": "temperature_2m_min",
    "high": "temperature_2m_max",
    "rain_chance": "precipitation_probability_max",
    "rain_mm": "rain_sum",
    "gusts": "wind_gusts_10m_max",
}
HOURLY_FIELDS = {
    "temperature": "temperature_2m",
    "rain_chance": "precipitation_probability",
    "precipitation_mm": "precipitation",
    "wind": "wind_speed_10m",
    "gusts": "wind_gusts_10m",
}
FRESH_FOR = timedelta(hours=3)
RETRY_AFTER = timedelta(minutes=10)


def forecast_locations(outing):
    start = {
        "label": "Trailhead", "longitude": outing.walking_start.x,
        "latitude": outing.walking_start.y, "elevation": None,
    }
    locations = [start]
    profiles = outing.trail.track_point_elevations_m
    if outing.geometry != outing.trail.geometry or len(profiles) != len(outing.geometry):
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
        "daily": ",".join(FIELDS.values()), "hourly": ",".join(HOURLY_FIELDS.values()),
        "timezone": "auto", "timeformat": "unixtime", "forecast_days": 7,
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
        if len(dates) != 7 or any(b - a != timedelta(days=1) for a, b in zip(dates, dates[1:])):
            raise ValueError("Expected seven consecutive forecast days.")
        days = [
            {"date": day.isoformat(), **{key: daily[field][i] for key, field in FIELDS.items()}}
            for i, day in enumerate(dates)
        ]
        hourly = item["hourly"]
        times = hourly["time"]
        if not times or any(b - a != 3600 for a, b in zip(times, times[1:])):
            raise ValueError("Expected consecutive hourly forecasts.")
        hours = [
            {"time": stamp, **{key: hourly[field][i] for key, field in HOURLY_FIELDS.items()}}
            for i, stamp in enumerate(times)
        ]
        forecasts.append({
            "timezone": item["timezone"], "elevation": item["elevation"],
            "grid_latitude": item["latitude"], "grid_longitude": item["longitude"],
            "days": days, "hours": hours,
        })
    return forecasts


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
            "attempted_at": now - RETRY_AFTER,
        },
    )
    if snapshot.locations != locations:
        snapshot.locations = locations
        snapshot.longitude = longitude
        snapshot.latitude = latitude
        snapshot.days = []
        snapshot.forecasts = []
        snapshot.fetched_at = None
        snapshot.attempted_at = now - RETRY_AFTER
        snapshot.save(update_fields=[
            "locations", "longitude", "latitude", "days", "forecasts", "fetched_at", "attempted_at",
        ])
    stale = snapshot.fetched_at is None or now - snapshot.fetched_at >= FRESH_FOR
    if stale and now - snapshot.attempted_at >= RETRY_AFTER:
        claimed = ForecastSnapshot.objects.filter(
            pk=snapshot.pk, attempted_at=snapshot.attempted_at, locations=locations,
        ).update(attempted_at=now)
        if claimed:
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
        hours_by_day = {}
        for hour in forecast["hours"]:
            local_time = datetime.fromtimestamp(hour["time"], zone)
            hours_by_day.setdefault(local_time.date(), []).append({**hour, "time": local_time})
        days = []
        for row in forecast["days"]:
            day = date.fromisoformat(row["date"])
            if today <= day < today + timedelta(days=7):
                days.append({**row, "date": day, "hours": hours_by_day.get(day, [])})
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

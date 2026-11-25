import json
from datetime import date, timedelta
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
FRESH_FOR = timedelta(hours=3)
RETRY_AFTER = timedelta(minutes=10)


def fetch_forecast(longitude, latitude):
    query = urlencode({
        "latitude": latitude, "longitude": longitude, "daily": ",".join(FIELDS.values()),
        "timezone": "auto", "forecast_days": 7, "temperature_unit": "celsius",
        "wind_speed_unit": "kmh", "precipitation_unit": "mm",
    })
    with urlopen(f"{FORECAST_URL}?{query}", timeout=4) as response:
        payload = json.load(response)
    timezone_name = payload["timezone"]
    ZoneInfo(timezone_name)
    daily = payload["daily"]
    dates = [date.fromisoformat(day) for day in daily["time"]]
    if len(dates) != 7 or any(b - a != timedelta(days=1) for a, b in zip(dates, dates[1:])):
        raise ValueError("Expected seven consecutive forecast days.")
    days = [
        {"date": day.isoformat(), **{key: daily[field][i] for key, field in FIELDS.items()}}
        for i, day in enumerate(dates)
    ]
    return timezone_name, days


def weather_for(outing):
    if not settings.OPEN_METEO_ENABLED:
        return None

    longitude, latitude = outing.walking_start.coords
    now = timezone.now()
    snapshot, _ = ForecastSnapshot.objects.get_or_create(
        outing=outing,
        defaults={
            "longitude": longitude, "latitude": latitude,
            "attempted_at": now - RETRY_AFTER,
        },
    )
    if (snapshot.longitude, snapshot.latitude) != (longitude, latitude):
        snapshot.longitude = longitude
        snapshot.latitude = latitude
        snapshot.days = []
        snapshot.fetched_at = None
        snapshot.attempted_at = now - RETRY_AFTER
        snapshot.save(update_fields=["longitude", "latitude", "days", "fetched_at", "attempted_at"])
    stale = snapshot.fetched_at is None or now - snapshot.fetched_at >= FRESH_FOR
    if stale and now - snapshot.attempted_at >= RETRY_AFTER:
        claimed = ForecastSnapshot.objects.filter(
            pk=snapshot.pk, attempted_at=snapshot.attempted_at,
            longitude=longitude, latitude=latitude,
        ).update(attempted_at=now)
        if claimed:
            try:
                zone, days = fetch_forecast(longitude, latitude)
            except (OSError, ValueError, KeyError, TypeError, IndexError, ZoneInfoNotFoundError):
                pass
            else:
                ForecastSnapshot.objects.filter(
                    pk=snapshot.pk, attempted_at=now, longitude=longitude, latitude=latitude,
                ).update(timezone_name=zone, days=days, fetched_at=now)
        snapshot.refresh_from_db()
    if not snapshot.days:
        return None
    today = now.astimezone(ZoneInfo(snapshot.timezone_name)).date()
    days = []
    for row in snapshot.days:
        day = date.fromisoformat(row["date"])
        if today <= day < today + timedelta(days=7):
            days.append({**row, "date": day})
    if not days:
        return None
    return {
        "days": days, "fetched_at": snapshot.fetched_at,
        "stale": snapshot.fetched_at is None or now - snapshot.fetched_at >= FRESH_FOR,
    }

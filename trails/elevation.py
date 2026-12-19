"""Elevation samples in source-track order, without invented links across segments."""
from trails.elevation_data import placeholder_profile
from trails.services import outing_matches_track
from math import asin, cos, isfinite, radians, sin, sqrt


def elevation_profile(outing):
    geometry = outing.geometry
    profiles = outing.trail.track_point_elevations_m
    unavailable = {'status': 'unavailable', 'segments': [], 'distance_m': 0}
    if not outing_matches_track(outing) or len(profiles) != len(geometry):
        return unavailable
    for line, heights in zip(geometry, profiles):
        if len(line) != len(heights) or any(not isinstance(z, (int, float)) or not isfinite(z) for z in heights):
            return unavailable
    if placeholder_profile(profiles):
        return unavailable
    distance = 0
    segments = []
    for line, heights in zip(geometry, profiles):
        points = []
        previous = None
        for (lon, lat), height in zip(line.coords, heights):
            if previous is not None:
                a_lon, a_lat = previous
                delta_lat, delta_lon = radians(lat-a_lat), radians(lon-a_lon)
                a = sin(delta_lat/2)**2 + cos(radians(a_lat))*cos(radians(lat))*sin(delta_lon/2)**2
                distance += 6371008.8 * 2 * asin(sqrt(min(1, max(0, a))))
            points.append({'distance_m': round(distance, 2), 'elevation_m': height,
                           'longitude': lon, 'latitude': lat})
            previous = lon, lat
        segments.append(points)
    return {'status': 'available', 'segments': segments, 'distance_m': round(distance, 2)}

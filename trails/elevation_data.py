"""Reject source elevation placeholders without treating individual zero values as missing."""

def placeholder_profile(segments):
    return bool(segments) and all(abs(height) < .01 for heights in segments for height in heights)


def track_elevation_summary(trail):
    values = (trail.track_ascent_m, trail.track_descent_m, trail.track_elevation_min_m, trail.track_elevation_max_m)
    return (None, None, None, None) if values == (0, 0, 0, 0) else values

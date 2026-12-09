from math import ceil, cos, radians

# Match the close-radius map before fitting the linework into the thumbnail.
SIMPLIFY_TOLERANCE = 0.00005


def render_thumbnail(geometry, start):
    """Render a standalone, fixed-size SVG from a WGS84 outing."""
    segments = [
        line.simplify(SIMPLIFY_TOLERANCE, preserve_topology=True).coords
        for line in geometry
        if len(line) > 1
    ]
    if not segments:
        raise ValueError("the outing has no drawable track segments")

    points = [point for segment in segments for point in segment]
    points.append(start.coords)
    min_lon, max_lon = min(p[0] for p in points), max(p[0] for p in points)
    min_lat, max_lat = min(p[1] for p in points), max(p[1] for p in points)
    longitude_scale = cos(radians((min_lat + max_lat) / 2))
    width = (max_lon - min_lon) * longitude_scale
    height = max_lat - min_lat
    scale = min(104 / (width or 1e-9), 64 / (height or 1e-9))

    def project(point):
        x = 8 + (104 - width * scale) / 2 + (point[0] - min_lon) * longitude_scale * scale
        y = 8 + (64 - height * scale) / 2 + (max_lat - point[1]) * scale
        return x, y

    paths = []
    for segment in segments:
        step = ceil(len(segment) / 120)
        sampled = (*segment[:-1:step], segment[-1])
        commands = []
        for index, point in enumerate(sampled):
            x, y = project(point)
            command = "L" if index else "M"
            commands.append(f"{command}{x:.2f},{y:.2f}")
        paths.append(f'<path d="{" ".join(commands)}"/>')

    x, y = project(start.coords)
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="120" height="80" viewBox="0 0 120 80" '
        'fill="none" stroke="#252d20" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">'
        f'{"".join(paths)}<circle cx="{x:.2f}" cy="{y:.2f}" r="2.5" fill="#f5f3eb"/></svg>\n'
    )

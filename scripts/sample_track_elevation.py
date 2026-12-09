"""Add elevations from a local Copernicus GLO-30 raster to a GeoJSON snapshot."""
import argparse
from bisect import bisect_right
import gzip
import json
from math import ceil, cos, hypot, isfinite, radians
from pathlib import Path
import subprocess


def densify(line):
    if len(line) < 2:
        raise ValueError("A track section must contain at least two points.")
    points = [line[0][:2]]
    for start, finish in zip(line, line[1:]):
        x, y = start[:2]
        dx, dy = finish[0] - x, finish[1] - y
        pieces = max(1, ceil(hypot(dx * cos(radians(y)), dy) * 111_320 / 30))
        points.extend([x + dx * i / pieces, y + dy * i / pieces] for i in range(1, pieces))
        points.append(finish[:2])
    return points


def smooth_heights(line, heights):
    distances = [0.0]
    for (x1, y1), (x2, y2) in zip(line, line[1:]):
        step = hypot((x2 - x1) * cos(radians(y1)), y2 - y1) * 111_320
        distances.append(distances[-1] + step)

    def interpolate(distance):
        if distance <= 0:
            return heights[0]
        if distance >= distances[-1]:
            return heights[-1]
        left = bisect_right(distances, distance) - 1
        fraction = (distance - distances[left]) / (distances[left + 1] - distances[left])
        return heights[left] + fraction * (heights[left + 1] - heights[left])

    return [heights[0], *(
        sum(weight * interpolate(distance + offset) for offset, weight in (
            (-60, 1), (-30, 2), (0, 3), (30, 2), (60, 1),
        )) / 9
        for distance in distances[1:-1]
    ), heights[-1]]


def sample(snapshot, raster, output):
    opener = gzip.open if snapshot.suffix == ".gz" else open
    with opener(snapshot, "rt", encoding="utf-8") as file:
        data = json.load(file)
    tracks = []
    for feature in data["features"]:
        geometry = feature["geometry"]
        if geometry["type"] not in {"LineString", "MultiLineString"}:
            raise ValueError(f"Expected line geometry, got {geometry['type']}.")
        lines = [geometry["coordinates"]] if geometry["type"] == "LineString" else geometry["coordinates"]
        tracks.append((geometry, [densify(line) for line in lines]))
    points = [point for _, lines in tracks for line in lines for point in line]
    result = subprocess.run(
        ["gdallocationinfo", "-valonly", "-wgs84", "-r", "bilinear", str(raster)],
        input="".join(f"{x} {y}\n" for x, y in points),
        capture_output=True, check=True, text=True,
    )
    elevations = [float(value) for value in result.stdout.split()]
    if len(elevations) != len(points) or any(not isfinite(z) or not -200 <= z <= 4000 for z in elevations):
        raise ValueError("The raster did not supply valid elevation for every point.")
    cursor = 0
    for geometry, lines in tracks:
        elevated = []
        for line in lines:
            heights = elevations[cursor:cursor + len(line)]
            cursor += len(line)
            filtered = smooth_heights(line, heights)
            elevated.append([[*point, round(z, 1)] for point, z in zip(line, filtered)])
        geometry["coordinates"] = elevated[0] if geometry["type"] == "LineString" else elevated
    output.write_bytes(gzip.compress(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode(), mtime=0))
    print(f"Sampled {len(points):,} points across {len(tracks)} tracks.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("raster", type=Path)
    parser.add_argument("output", type=Path, help="Destination gzip-compressed GeoJSON.")
    args = parser.parse_args()
    sample(args.snapshot, args.raster, args.output)

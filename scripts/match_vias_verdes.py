"""Reconcile the FFE inventory against licensed IGN corridors.

Requires Shapely and pyproj. Outputs one decision per FFE entry and drafts
GeoJSON and review metadata for routes that pass the checks.
"""
import argparse
from collections import defaultdict
import csv
from difflib import SequenceMatcher
from heapq import heappop, heappush
from itertools import count
import json
from pathlib import Path
import re
import unicodedata

from pyproj import Transformer
from shapely import transform
from shapely.geometry import LineString, MultiLineString, Point, mapping, shape
from shapely.ops import linemerge, substring


TO_METRES = Transformer.from_crs(4326, 3035, always_xy=True).transform
TO_WGS84 = Transformer.from_crs(3035, 4326, always_xy=True).transform
ENDPOINT_TOLERANCE = 40
JOIN_TOLERANCE = 12


def fold(value):
    return unicodedata.normalize("NFKD", value.casefold()).encode("ascii", "ignore").decode()


def route_name(value):
    return re.sub(r"\b(camino|natural|via|verde|de|del|la|el|los|las|fc|tramo)\b", "", fold(value))


def group_corridors(features):
    groups = defaultdict(list)
    for feature in features:
        groups[feature["properties"]["Vial_id"]].append(feature)
    for key, features in groups.items():
        name = features[0]["properties"]["Vial_Nombre"]
        lines = [shape(f["geometry"]) for f in features
                 if f["properties"]["Estadofis"] == "En servicio" and f["properties"]["TipoVehic"] != "Solo bici"]
        if lines:
            merged = linemerge(lines)
            geometry = transform(merged, TO_METRES, interleaved=False)
            yield key, name, geometry


def trace(geometry, start, finish, expected):
    lines = [geometry] if geometry.geom_type == "LineString" else list(geometry.geoms)
    nodes = {"start": start, "finish": finish}
    graph = defaultdict(list)

    def edge(a, b, weight, segment):
        graph[a].append((b, weight, segment))
        graph[b].append((a, weight, LineString(list(segment.coords)[::-1]) if segment else None))

    for i, line in enumerate(lines):
        stops = [(0, (i, 0)), (line.length, (i, 1))]
        for label, point in (("start", start), ("finish", finish)):
            distance = line.distance(point)
            if distance <= ENDPOINT_TOLERANCE:
                position = line.project(point)
                key = (i, label)
                stops.append((position, key))
                edge(label, key, distance * 10, None)
        stops.sort(key=lambda stop: stop[0])
        for (a, first), (b, second) in zip(stops, stops[1:]):
            edge(first, second, b - a, substring(line, a, b) if a < b else None)
        nodes[i, 0], nodes[i, 1] = Point(line.coords[0]), Point(line.coords[-1])
    ends = [key for key in nodes if isinstance(key, tuple)]
    for i, first in enumerate(ends):
        for second in ends[i+1:]:
            if first[0] != second[0] and (gap := nodes[first].distance(nodes[second])) <= JOIN_TOLERANCE:
                edge(first, second, gap * 20, None)

    visited = set()
    order = count()
    queue = [(0, next(order), "start", [])]
    while queue:
        cost, _, key, segments = heappop(queue)
        if key in visited:
            continue
        visited.add(key)
        if key == "finish":
            length = sum(segment.length for segment in segments)
            if segments and abs(length - expected) <= max(150, expected * 0.1):
                joined = []
                for segment in segments:
                    if joined and joined[-1][-1] == segment.coords[0]:
                        joined[-1].extend(segment.coords[1:])
                    else:
                        joined.append(list(segment.coords))
                return transform(LineString(joined[0]) if len(joined) == 1 else MultiLineString(joined), TO_WGS84, interleaved=False)
            return None
        for other, weight, segment in graph[key]:
            if other not in visited:
                heappush(queue, (cost + weight, next(order), other, [*segments, segment] if segment else segments))
    return None


def classify(entry, corridors, existing, holds, used):
    if entry["id"] in holds:
        return "manual geometry hold", holds[entry["id"]], None
    if entry["id"] in existing:
        return "already published", existing[entry["id"]], None
    if "sheet_error" in entry:
        return "route sheet unavailable", "", None
    fields = entry["fields"]
    modes = fold(" ".join(fields.get("ciclistas", [])))
    walking = re.search(r"sender|peat[oó]n|caminantes|a pie|paseantes", modes)
    cycling = re.search(r"ciclis|bicicleta", modes)
    if not walking:
        return ("only cycling listed" if cycling else "walking use undocumented"), "", None
    surface = " ".join(fields.get("terreno", []))
    if not surface:
        return "surface undocumented", "", None
    if re.fullmatch(r"(asfalto|asfaltado|pavimentado)(\s*\([^)]*\))?\.?", fold(surface).strip()):
        return "paved-only surface", "", None
    start, finish = fields.get("inicio"), fields.get("fin")
    length = re.fullmatch(r"(\d+(?:[,.]\d+)?)\s*km\.?", entry["listed_length"], re.I)
    if not (start and finish and all(isinstance(p[0], float) for p in (start, finish)) and length):
        return "missing or ambiguous trailheads or official length", "", None
    km = float(length[1].replace(",", "."))
    start, finish = (Point(TO_METRES(*point)) for point in (start, finish))
    if start.distance(finish) < 70:
        return "loop requires separate track validation", "", None
    candidates = []
    endpoints_matched = []
    for key, name, geom in corridors:
        likeness = SequenceMatcher(None, route_name(entry["name"]), route_name(name)).ratio()
        if likeness < .42:
            continue
        if geom.distance(start) > ENDPOINT_TOLERANCE or geom.distance(finish) > ENDPOINT_TOLERANCE:
            continue
        endpoints_matched.append(key)
        if track := trace(geom, start, finish, km * 1000):
            candidates.append((key, track))
    if not endpoints_matched:
        return "no IGN corridor matched both FFE endpoints", "", None
    if not candidates:
        return "IGN continuity or length mismatch", ", ".join(endpoints_matched), None
    if len(candidates) > 1:
        return "multiple geometry matches", ", ".join(key for key, _ in candidates), None
    key, track = candidates[0]
    if key in used:
        return "IGN corridor already published or matched", key, None
    used.add(key)
    identifier = f"FFE-{entry['id']}"
    return "verified track", key, (
        {"type": "Feature", "properties": {"id": identifier, "name": entry["name"], "length_km": km},
         "geometry": mapping(track)},
        {"use": "shared" if cycling else "walking", "evidence": entry["url"],
         "surface": surface[:200], "multipart_checked": track.geom_type == "MultiLineString"},
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("inventory", "ign_segments", "existing", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    inventory = json.loads(args.inventory.read_text())
    corridors = list(group_corridors(json.loads(args.ign_segments.read_text())["features"]))
    crosswalk = json.loads(args.existing.read_text())
    existing = crosswalk["published"]
    used = {value.split(":")[1].removeprefix("IGN-").split("-")[0]
            for value in existing.values() if value.startswith("VV:IGN-")}
    args.output.mkdir(parents=True, exist_ok=True)
    features, reviews = [], {}
    with (args.output / "ffe-coverage.csv").open("w", newline="", encoding="utf-8") as file:
        report = csv.writer(file)
        report.writerow(["ffe_id", "name", "province", "route_sheet", "activity", "surface", "decision", "match"])
        for entry in inventory:
            decision, key, result = classify(entry, corridors, existing, crosswalk["hold"], used)
            fields = entry.get("fields", {})
            report.writerow([entry["id"], entry["name"], entry["province"], entry["url"],
                             " ".join(fields.get("ciclistas", [])), " ".join(fields.get("terreno", [])),
                             decision, key])
            if result:
                feature, review = result
                features.append(feature)
                reviews[feature["properties"]["id"]] = review
    (args.output / "routes.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": features}, ensure_ascii=False))
    (args.output / "reviews.json").write_text(json.dumps(reviews, ensure_ascii=False, indent=2))
    print(f"Accounted for {len(inventory)} FFE entries; {len(features)} additional tracks verified.")


if __name__ == "__main__":
    main()

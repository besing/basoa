"""Prepare the licensed CNIG import and check each published alignment."""
import argparse
from collections import defaultdict
import csv
import gzip
from heapq import heappop, heappush
import json
from itertools import chain
import math
from pathlib import Path
import re
import unicodedata
import xml.etree.ElementTree as ET

from match_cnig_vias_verdes import distance


def fold(text):
    return unicodedata.normalize("NFKD", text.casefold()).encode("ascii", "ignore").decode()

SOURCE = "https://centrodedescargas.cnig.es/CentroDescargas/vias-verdes"
CREDIT = "Derived from Vías Verdes, © Fundación de los Ferrocarriles Españoles (FFE), distributed by CNIG, CC BY 4.0"


def read_track(path):
    segments = []
    for segment in ET.parse(path).findall(".//{*}trkseg"):
        points = [
            (float(p.get("lon")), float(p.get("lat")), float(p.findtext("{*}ele", "nan")))
            for p in segment.findall("{*}trkpt")
        ]
        if len(points) > 1:
            segments.append(points)
    return segments


def length(segments):
    return sum(distance(a[:2], b[:2]) for line in segments for a, b in zip(line, line[1:]))


def oriented_chain(segments, start, finish):
    remaining = list(segments)
    ordered = []
    point = start
    while remaining:
        gap, index, reverse = min(
            (distance(point[:2], line[end][:2]), i, end == -1)
            for i, line in enumerate(remaining) for end in (0, -1)
        )
        if gap > (100 if not ordered else 30):
            return None
        line = remaining.pop(index)
        ordered.append(line[::-1] if reverse else line)
        point = ordered[-1][-1]
    return ordered if distance(point[:2], finish[:2]) <= 100 else None


def route_repeated_edges(segments, start, finish, expected):
    graph = defaultdict(dict)
    heights = {}
    for line in segments:
        for a, b in zip(line, line[1:]):
            first, second = a[:2], b[:2]
            if first == second:
                continue
            if second not in graph[first]:
                gap = distance(first, second)
                graph[first][second] = graph[second][first] = gap
            heights.setdefault(first, a[2])
            heights.setdefault(second, b[2])
    if not graph or start == finish:
        return None
    source = min(graph, key=lambda point: distance(start, point))
    target = min(graph, key=lambda point: distance(finish, point))
    if source == target or max(distance(start, source), distance(finish, target)) > 100:
        return None
    queue = [(0, source, None)]
    previous = {}
    while queue:
        travelled, point, parent = heappop(queue)
        if point in previous:
            continue
        previous[point] = parent
        if point == target:
            if abs(travelled - expected) > max(150, expected * 0.1):
                return None
            line = []
            while point is not None:
                line.append((*point, heights[point]))
                point = previous[point]
            return [line[::-1]]
        for neighbour, edge_length in graph[point].items():
            if neighbour not in previous:
                heappush(queue, (travelled + edge_length, neighbour, point))
    return None


def height_grid(segments):
    grid = defaultdict(list)
    for line in segments:
        for a, b in zip(line, line[1:]):
            steps = max(1, math.ceil(distance(a[:2], b[:2]) / 8))
            for step in range(steps + 1):
                point = tuple(x + (y - x) * step / steps for x, y in zip(a, b))
                grid[grid_cell(point)].append(point)
    return grid


def grid_cell(point):
    return tuple(math.floor(value * 3000) for value in point[:2])


def transfer_heights(geometry, segments):
    grid = height_grid(segments)
    lines = geometry["coordinates"] if geometry["type"] == "MultiLineString" else [geometry["coordinates"]]
    result = []
    for line in lines:
        projected = []
        for point in line:
            x, y = grid_cell(point)
            candidates = chain.from_iterable(
                grid.get((x + dx, y + dy), ()) for dx in (-1, 0, 1) for dy in (-1, 0, 1)
            )
            offset, height = min(
                ((distance(point[:2], sample[:2]), sample[2]) for sample in candidates),
                default=(math.inf, 0),
            )
            if offset > 25:
                return None
            projected.append([*point[:2], round(height, 2)])
        result.append(projected)
    return result


def itinerary_length(row):
    match = re.fullmatch(r"(\d+(?:[,.]\d+)?)\s*(km|m)\.?", row["ffe_length"], re.I)
    if match:
        return float(match[1].replace(",", ".")) * (1000 if match[2].lower() == "km" else 1)
    return float(row["cnig_km"]) * 1000


def reviewed_endpoints(key, start, finish, segments):
    if key == "194":
        # The FFE sheet stores these as degree strings in latitude/longitude order.
        start, finish = (tuple(float(value.strip(" °")) for value in p[0].split(",")[::-1])
                         for p in (start, finish))
    if key in {"41", "193"} and len(segments) == 1:
        # The route sheets repeat the same endpoint. The FFE national brochure
        # corroborates the complete CNIG lines at 9.13 km and 2.33 km.
        line = segments[0]
        if distance(start[:2], line[0][:2]) <= 10:
            finish = line[-1][:2]
        elif distance(start[:2], line[-1][:2]) <= 10:
            start = line[0][:2]
    return start, finish


def senda_del_oso_walk(segments, west, north):
    """Trace the FFE network and walk the Entrago branch out and back."""
    graph = defaultdict(dict)
    points = {}
    for line in segments:
        nodes = [tuple(round(value, 6) for value in point[:2]) for point in line]
        for node, point in zip(nodes, line):
            points.setdefault(node, point)
        for a, b in zip(nodes, nodes[1:]):
            if a != b and b not in graph[a]:
                graph[a][b] = graph[b][a] = distance(a, b)

    def trace(start, finish):
        source, target = (min(graph, key=lambda node: distance(node, end)) for end in (start, finish))
        if max(distance(source, start), distance(target, finish)) > 25:
            raise ValueError("Senda del Oso section endpoint is missing from CNIG.")
        queue = [(0, source, None)]
        previous = {}
        while queue:
            travelled, node, parent = heappop(queue)
            if node in previous:
                continue
            previous[node] = parent
            if node == target:
                route = []
                while node is not None:
                    route.append(points[node])
                    node = previous[node]
                return route[::-1]
            for neighbour, edge_length in graph[node].items():
                if neighbour not in previous:
                    heappush(queue, (travelled + edge_length, neighbour, node))
        raise ValueError("Senda del Oso section is disconnected in CNIG.")

    junction = (-6.037319, 43.228425)
    southeast = (-5.956376, 43.147865)
    sections = [trace(north, junction), trace(junction, west), trace(junction, southeast)]
    if not 41000 <= length(sections) <= 41400:
        raise ValueError("Senda del Oso sections differ from the 41.2 km FFE map.")
    stem, entrago, quiros = sections
    return [stem + entrago[1:] + entrago[-2::-1] + quiros[1:]]


def candidate(row, entry, segments):
    if row["cnig_state"] != "Acondicionada":
        return None, "CNIG does not list an open, conditioned route"
    fields = entry.get("fields", {})
    start, finish = fields.get("inicio"), fields.get("fin")
    start, finish = reviewed_endpoints(entry["id"], start, finish, segments)
    if not all(point and all(isinstance(value, (int, float)) for value in point) for point in (start, finish)):
        return None, "FFE trailheads incomplete"
    if entry["id"] == "27":
        return senda_del_oso_walk(segments, start, finish), "connected CNIG walk with Entrago branch retraced"
    measured = length(segments)
    expected = itinerary_length(row)
    if abs(measured - expected) > max(150, expected * 0.1):
        if measured > expected * 1.15 and len(segments) > 10:
            if recovered := route_repeated_edges(segments, start, finish, expected):
                return recovered, "new outing from repeated GPX linework"
        return None, "track length differs from itinerary"
    ordered = oriented_chain(segments, start, finish)
    if not ordered:
        return None, "track sections or endpoints fail continuity check"
    return ordered, "new outing"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("data", "inventory", "batch", "audit"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--ffe-reference", type=Path, required=True)
    args = parser.parse_args()
    published = {}
    reviews = {}
    for stem in ("vias-verdes", "vias-verdes-ign", "vias-verdes-ffe"):
        manifest = json.loads((args.data / f"{stem}.review.json").read_text())
        with gzip.open(args.data / f"{stem}.geojson.gz", "rt") as file:
            published.update((f["properties"]["id"], f) for f in json.load(file)["features"])
        for key, review in manifest["routes"].items():
            reviews[key] = {**review, "geometry_source": review.get("geometry_source", manifest["source_url"]),
                            "geometry_attribution": review.get("geometry_attribution", manifest["attribution"]),
                            "source_date": review.get("source_date", manifest["source_date"]),
                            "elevation_source": review.get("elevation_source", manifest.get("elevation_source"))}
    inventory = {row["id"]: row for row in json.loads(args.inventory.read_text())}
    with (args.data / "vias-verdes-cnig-crosswalk.csv").open() as file:
        rows = list(csv.DictReader(file))
    features, approved, audit = [], {}, []
    for row in rows:
        key = row["ffe_id"]
        if not key:
            continue
        if not row["gpx"] or row["elevation"] != "source profile":
            audit.append((key, row["name"], "", "official GPX match unresolved"))
            continue
        segments = read_track(args.batch / row["gpx"])
        if not segments:
            audit.append((key, row["name"], "", "GPX has no line segments"))
            continue
        if row["basoa_source_ids"]:
            for source_id in row["basoa_source_ids"].split(", "):
                route_id = source_id.removeprefix("VV:")
                route = published[route_id]
                heights = transfer_heights(route["geometry"], segments)
                if heights:
                    features.append({**route, "geometry": {"type": "MultiLineString", "coordinates": heights}})
                    approved[route_id] = {**reviews[route_id], "multipart_checked": True, "elevation_source": SOURCE}
                audit.append((key, row["name"], source_id,
                              "official profile updated" if heights else "published alignment differs from GPX"))
            continue
        lines, decision = candidate(row, inventory[key], segments)
        if not lines and decision in {
            "track length differs from itinerary", "track sections or endpoints fail continuity check",
        }:
            reference_path = args.ffe_reference / f"{key}.gpx"
            if reference_path.is_file():
                from recover_cnig_vias_verdes import recover_track

                lines = recover_track(segments, read_track(reference_path), itinerary_length(row))
                if lines:
                    decision = "new outing corroborated by FFE viewer"
        route_id = f"FFE-{key}"
        audit.append((key, row["name"], f"VV:{route_id}" if lines else "", decision))
        if lines and key in {"41", "193", "194"}:
            audit[-1] = (*audit[-1][:3], "new outing with corrected route-sheet trailheads")
        if lines:
            features.append({
                "type": "Feature",
                "properties": {"id": route_id, "name": row["name"], "length_km": round(length(lines) / 1000, 3)},
                "geometry": {"type": "MultiLineString", "coordinates": lines},
            })
            approved[route_id] = {
                "use": ("shared" if "ciclis" in fold(row["activity"]) else "walking")
                if "sender" in fold(row["activity"]) else "unreviewed",
                "include_unverified_use": "sender" not in fold(row["activity"]),
                "evidence": row["route_sheet"], "surface": row["surface"][:200], "multipart_checked": True,
            }
    with (args.data / "vias-verdes-cnig.geojson.gz").open("wb") as file:
        file.write(gzip.compress(json.dumps({"type": "FeatureCollection", "features": features},
                                            separators=(",", ":"), ensure_ascii=False).encode(), mtime=0))
    manifest = {"source_url": SOURCE, "source_date": None, "attribution": CREDIT,
                "elevation_source": SOURCE, "routes": approved}
    (args.data / "vias-verdes-cnig.review.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    with args.audit.open("w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["ffe_id", "name", "basoa_source_id", "decision"])
        writer.writerows(audit)


if __name__ == "__main__":
    main()

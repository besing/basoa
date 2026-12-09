"""Crosswalk the FFE inventory against the CNIG GeoPackage and GPX batch."""
import argparse
from collections import defaultdict
import csv
import json
import math
from pathlib import Path
import re
import subprocess
import unicodedata
import xml.etree.ElementTree as ET


# Catalogue IDs added or reassigned since the CNIG export. Section names
# distinguish the Cieza and Yecla routes and the two Daroca alignments.
ALIASES = {
    "11": "VVSAL1_106", "85": "VVGASO_002", "124": "VVALME_008",
    "170": "VVDARO_112", "172": "VVXIX3_141", "174": "VVPASx_088",
    "178": "VVALDE_003", "181": "VVBENI_004", "186": "VVTHAR_151",
    "187": "VVCIEZ_046", "188": "VVXIX4_138", "189": "VVALDE_006",
    "190": "VVARGA_144", "191": "VVMAN1_070", "192": "VVSEGU_108", "193": "VVBARA_195",
    "194": "VVBURJ_001", "195": "VVCANT_001", "196": "VVFOBJ_196",
    "197": "VVTARR_160",
}


def filename_key(value):
    return unicodedata.normalize("NFKD", value.casefold().replace("-", "_")).encode("ascii", "ignore").decode()


def distance(a, b):
    lon_a, lat_a = map(math.radians, a)
    lon_b, lat_b = map(math.radians, b)
    haversine = math.sin((lat_b - lat_a) / 2) ** 2 + (
        math.cos(lat_a) * math.cos(lat_b) * math.sin((lon_b - lon_a) / 2) ** 2
    )
    return 12742000 * math.asin(math.sqrt(haversine))


def read_track(path):
    points = []
    elevations = []
    length = 0
    for segment in ET.parse(path).findall(".//{*}trkseg"):
        previous = None
        for node in segment.findall("{*}trkpt"):
            point = (float(node.get("lon")), float(node.get("lat")))
            points.append(point)
            elevations.append(float(node.findtext("{*}ele", "nan")))
            if previous is not None:
                length += distance(previous, point)
            previous = point
    usable = bool(elevations) and all(-100 <= z <= 4000 for z in elevations)
    return points, length, usable and min(elevations) != max(elevations)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("inventory", "coverage", "published_crosswalk", "batch", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    geojson = subprocess.check_output([
        "ogr2ogr", "-f", "GeoJSON", "/vsistdout/",
        str(args.batch / "ViasVerdes.gpkg"), "-nlt", "NONE",
    ])
    sources = {}
    by_ffe = defaultdict(list)
    for feature in json.loads(geojson)["features"]:
        props = feature["properties"]
        key = props["id"]
        sources[key] = props
        if match := re.search(r"[?&]id=(\d+)", props["url_info"] or ""):
            by_ffe[match[1]].append(key)
    paths = {filename_key("_".join(p.stem.split("_")[:2])): p for p in args.batch.glob("*.gpx")}
    with args.coverage.open() as file:
        coverage = {row["ffe_id"]: row for row in csv.DictReader(file)}
    inventory = json.loads(args.inventory.read_text())
    published = json.loads(args.published_crosswalk.read_text())["published"]
    rows = []
    used = set()
    for entry in inventory:
        key = entry["id"]
        candidates = [ALIASES[key]] if key in ALIASES else by_ffe[key]
        row = dict(coverage[key])
        row["basoa_source_ids"] = published.get(key, "")
        if row["decision"] == "verified track":
            row["basoa_source_ids"] = f"VV:FFE-{key}"
        row.update(cnig_match="", cnig_name="", cnig_state="", gpx="",
                   gpx_km="", cnig_km="", ffe_length=entry["listed_length"], start_offset_m="",
                   finish_offset_m="", elevation="", alignment_check="")
        row["cnig_candidates"] = " | ".join(candidates)
        if len(candidates) == 1:
            source = candidates[0]
            if source in used:
                raise ValueError(f"CNIG record matched twice: {source}")
            used.add(source)
            props = sources[source]
            row.update(cnig_match="reviewed catalogue alias" if key in ALIASES else "FFE identifier",
                       cnig_name=props["nombre"], cnig_state=props["estado"], cnig_km=props["longitud"])
            if path := paths.get(filename_key(source)):
                points, length, usable = read_track(path)
                row.update(gpx=path.name, gpx_km=round(length / 1000, 3),
                           elevation="source profile" if usable else "profile needs review")
                for field, column in (("inicio", "start_offset_m"), ("fin", "finish_offset_m")):
                    coordinate = entry.get("fields", {}).get(field)
                    if points and coordinate and isinstance(coordinate[0], (float, int)):
                        row[column] = round(min(distance(coordinate, point) for point in points))
                offsets = [row["start_offset_m"], row["finish_offset_m"]]
                expected = props["longitud"]
                if expected and abs(length / 1000 - expected) > max(0.15, expected * 0.1):
                    row["alignment_check"] = "GPX length differs from CNIG catalogue"
                elif any(value != "" and value > 100 for value in offsets):
                    row["alignment_check"] = "FFE trailhead differs"
                elif "" in offsets:
                    row["alignment_check"] = "FFE trailheads incomplete"
                else:
                    row["alignment_check"] = "length and trailhead proximity pass"
        else:
            row["cnig_match"] = "section ambiguity" if candidates else "no catalogue match"
        rows.append(row)
    for source in sorted(sources.keys() - used):
        props = sources[source]
        rows.append(dict(cnig_candidates=source, cnig_match="CNIG only or alternate section",
                         cnig_name=props["nombre"], cnig_state=props["estado"],
                         cnig_km=props["longitud"],
                         gpx=paths[filename_key(source)].name if filename_key(source) in paths else ""))
    with args.output.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()

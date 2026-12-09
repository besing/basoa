"""Reconcile previously withheld Esri walking stages with official MAPA tracks."""
import argparse
import csv
import gzip
import json
from itertools import pairwise
from math import isfinite
from pathlib import Path
import re
import xml.etree.ElementTree as ET

from pyproj import Transformer
from shapely import force_2d, line_merge, reverse, transform
from shapely.geometry import MultiLineString, Point, mapping, shape
from shapely.strtree import STRtree

from match_cnig_vias_verdes import distance
from prepare_cnig_vias_verdes import fold, read_track


MAPA = "https://www.mapa.gob.es/es/cartografia-y-sig/ide/descargas/desarrollo-rural/red-caminos-naturales"
PORTAL = "https://caminosnaturales.es/es/red-de-caminos-naturales"
CREDIT = "Derived from Caminos Naturales, © Ministerio de Agricultura, Pesca y Alimentación"
WALKING_GUIDES = {
    "Camino Natural de la Hoya de Huesca": "sector-noreste/hoya-de-huesca",
    "Camino Natural de las Muntanyes de Prades": "sector-noreste/muntanyes-prades",
    "Camino Natural de los hayedos y robledales de Riaza": "sector-centro/riaza",
    "Camino Natural Senda del Pastoreo": "sector-noreste/senda-del-pastoreo",
    "Camino Natural de Fuerteventura": "sector-canario/fuerteventura",
    "Camino Natural de las sendas en Abalo": "sector-noroeste/sendas-abalo",
    "Camino Natural de las rutas ecológicas del río Catoira": "sector-noroeste/ecologicas-catoira",
    "Camino Natural dos Arrieiros": "sector-noroeste/dos-arrieiros",
}
TO_METRES = Transformer.from_crs(4326, 3035, always_xy=True).transform


def projected(track):
    return transform(force_2d(track), TO_METRES, interleaved=False)


def components(track):
    return [track] if track.geom_type == "LineString" else list(track.geoms)


def profile_problem(track):
    lines = [list(line.coords) for line in components(track)]
    points = [point for line in lines for point in line]
    if not all(len(p) == 3 and isfinite(p[2]) and -100 <= p[2] <= 4000 for p in points):
        return "missing or invalid official elevation"
    if max(p[2] for p in points) - min(p[2] for p in points) < .1:
        return "constant official elevation"
    for line in lines:
        for a, b in pairwise(line):
            gap = distance(a[:2], b[:2])
            if abs(a[2] - b[2]) > max(10, gap * 1.5):
                return "abrupt elevation jump"
            if gap > 500:
                return "track points over 500 m apart"
    for a, b in pairwise(lines):
        if distance(a[-1][:2], b[0][:2]) > 15 or abs(a[-1][2] - b[0][2]) > 15:
            return "multipart gap or ambiguous ordering"
    return ""


def reference_profile(path):
    lines = read_track(path)
    if not lines:
        return None
    return MultiLineString(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("data", "downloads", "report"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    with (args.data / "caminos-naturales-stage-audit.csv").open() as file:
        pending = {row["stage_id"]: row for row in csv.DictReader(file)
                   if row["decision"] == "no verified equivalent publisher track"}
    esri = json.loads((args.downloads / "caminos-naturales-arcgis.geojson").read_text())["features"]
    mapa = json.loads((args.downloads / "mapa-caminos-etapas-2026-xyz.geojson").read_text())["features"]
    candidates = []
    for row in mapa:
        props = row["properties"]
        stage = props.get("NOM_ETAPA") or props["NOM_CAMINO"]
        candidates.append((shape(row["geometry"]), MAPA, props["COD_CAMINO"], stage))
    for path in sorted((args.downloads / "mapa-caminos").glob("*.gpx")):
        try:
            track = reference_profile(path)
        except (ET.ParseError, ValueError):
            continue
        if track:
            candidates.append((track, PORTAL, path.name, path.stem))
    ign = args.downloads / "ign-nco" / "CaminosNaturales-tracks.json"
    if ign.exists():
        for row in json.loads(ign.read_text()):
            paths = (row.get("geometry") or {}).get("paths", [])
            props = row["attributes"]
            if paths and all(len(line) >= 2 for line in paths):
                candidates.append((
                    MultiLineString(paths), "https://nco.ign.es/server/rest/services/nco/CaminosNaturales/MapServer/1", props["sde.datos_nco.CNT.id"],
                    props["sde.datos_nco.CNT.nombre"] or "",
                ))
    bounds = [projected(record[0]) for record in candidates]
    index = STRtree(bounds)
    features, reviews, report = [], {}, []
    for row in esri:
        props = row["properties"]
        key = props["id"]
        if key not in pending:
            continue
        original = projected(shape(row["geometry"]))
        corridor = original.buffer(30)
        matches = []
        for i in index.query(corridor, predicate="intersects"):
            other = bounds[i]
            if abs(other.length - original.length) > max(100, original.length * .08):
                continue
            if other.intersection(corridor).length < other.length * .97:
                continue
            if original.intersection(other.buffer(30)).length < original.length * .97:
                continue
            matches.append(candidates[i])
        decision, source, code = "no same-stage official alignment in local archives", "", ""
        for track, source, code, title in sorted(matches, key=lambda match: match[1] != MAPA):
            combined = fold(" ".join((props["etapa"] or "", props["camino"], title)))
            if re.search(r"ciclista|ciclotur|cicloetapa|\bbtt\b|\bciclo\b", combined):
                decision = "cycling variant or conflicting activity"
                continue
            guide = WALKING_GUIDES.get(props["camino"])
            walking_verified = bool(guide or re.search(r"senderist|peatonal|a pie", combined))
            decision = profile_problem(track)
            if decision and decision != "multipart gap or ambiguous ordering":
                continue
            track = line_merge(track) if track.geom_type == "MultiLineString" else track
            lines = components(track)
            if len(lines) > 1:
                decision = "official multipart alignment needs ordered section review"
                continue
            endpoint = Point(components(original)[0].coords[0])
            aligned = projected(track)
            if endpoint.distance(Point(aligned.coords[-1])) < endpoint.distance(Point(aligned.coords[0])):
                track = reverse(track)
            decision = profile_problem(track)
            if decision:
                continue
            features.append({"type": "Feature", "properties": props, "geometry": mapping(track)})
            reviews[key] = {"use": "walking" if walking_verified else "unreviewed",
                            "include_unverified_use": not walking_verified, "evidence": f"{PORTAL}/camino-detalle/{guide}" if guide else PORTAL,
                            "geometry_source": source,
                            "elevation_source": source, "source_date": None}
            decision = "recovered with official elevation"
            break
        report.append((key, props["camino"], props["etapa"], len(matches), decision, source, code))
    assert len(report) == len(pending)
    with args.report.open("w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["stage_id", "itinerary", "stage", "matching_files", "decision", "source", "source_reference"])
        writer.writerows(report)
    if features:
        stem = args.data / "caminos-naturales-recovered"
        stem.with_suffix(".geojson.gz").write_bytes(gzip.compress(json.dumps(
            {"type": "FeatureCollection", "features": features}, ensure_ascii=False
        ).encode(), mtime=0))
        stem.with_suffix(".review.json").write_text(json.dumps(
            {"source_url": MAPA, "source_date": None, "attribution": CREDIT, "routes": reviews},
            indent=2, ensure_ascii=False,
        ) + "\n")


if __name__ == "__main__":
    main()

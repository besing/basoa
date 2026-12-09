"""Audit CNIG park archives and prepare independently walkable park routes."""
import argparse
from collections import Counter
import csv
import gzip
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET
from zipfile import ZipFile

from shapely import force_2d
from shapely.geometry import MultiLineString, mapping, shape
from shapely.strtree import STRtree

from prepare_cnig_vias_verdes import fold, read_track
from prepare_ign_walking_networks import raster_profile
from recover_caminos_naturales import profile_problem, projected


SOURCE = "https://centrodedescargas.cnig.es/CentroDescargas/rutas-parques-nacionales"
CREDIT = "Obra derivada de Rutas Parques Nacionales 2021-2024 CC-BY 4.0 ign.es"
DEM = "https://doi.org/10.5270/ESA-c5d3d65"
ROUTE_ID = re.compile(r"^(\d+-\d+)(?:-|$)")
BRANCH = re.compile(r"-(?:Variante|Derivacion)(?:_\d+)?$", re.I)


def metadata(path):
    for place in ET.parse(path).findall(".//{*}Placemark"):
        values = {node.get("name"): node.text or "" for node in place.findall(".//{*}SimpleData")}
        if values.get("Tipo") in {"Principal", "Enlace"}:
            return values
    return {}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "output", "existing"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--raster", type=Path)
    args = parser.parse_args()
    files = {path.name: path for path in args.source.iterdir() if path.suffix.lower() in {".gpx", ".kml"}}
    park_ids = set()
    for path in args.source.glob("*.zip"):
        park_ids.add(int(path.stem.split("-")[0]))
        with ZipFile(path) as archive:
            corrupt = archive.testzip()
            if corrupt:
                raise ValueError(f"{path.name}: corrupt archive member {corrupt}")
            for name in archive.namelist():
                member = Path(name)
                if member.suffix.lower() in {".gpx", ".kml"}:
                    if member.name not in files or files[member.name].read_bytes() != archive.read(name):
                        raise ValueError(f"{path.name}: missing or conflicting loose copy of {member.name}")
    metadata_by_id = {ROUTE_ID.match(path.stem)[1]: (path.name, metadata(path))
                      for path in files.values() if path.suffix.lower() == ".kml" and ROUTE_ID.match(path.stem)}
    existing = json.loads(args.existing.read_text())
    lines = [shape(row["geometry"]) for row in existing]
    catalogue = STRtree(lines)
    accepted = {}
    features, reviews, audit = [], {}, []
    for path in sorted(files.values()):
        if path.suffix.lower() != ".gpx":
            continue
        key = ROUTE_ID.match(path.stem)[1]
        kml, attrs = metadata_by_id.get(key, ("", {}))
        label = attrs.get("Nombre", "")
        park = attrs.get("Parque Nacional", "")
        duplicate = ""
        elevation = ""
        if not label or not park:
            decision = "no matching route metadata"
        elif BRANCH.search(fold(path.stem)):
            decision = "branch or alternative component of parent route"
        elif re.search(r"bicicleta|todoterreno|todo terreno|barco|fluvial", fold(
            f"{path.stem.replace('_', ' ')} {attrs.get('Dificultad', '')}"
        )):
            decision = "cycling, motor or boat itinerary"
        else:
            sections = read_track(path)
            if not sections:
                decision = "no track geometry"
            else:
                track = MultiLineString(sections)
                decision = profile_problem(track)
                elevation_source = SOURCE
                if args.raster and decision in {"missing or invalid official elevation", "constant official elevation", "abrupt elevation jump"}:
                    if (fallback := raster_profile(sections, args.raster)) is not None:
                        track, decision, elevation_source = fallback, "", DEM
                km = projected(track).length / 1000
                expected = float(attrs["Longitud (km)"].replace(",", ".")) if attrs.get("Longitud (km)") else None
                if not decision and expected and abs(km - expected) > max(.2, expected * .15):
                    decision = "geometry length differs from KML route"
                if not decision:
                    horizontal = force_2d(track)
                    matches = [existing[i]["id"] for i in catalogue.query(horizontal) if horizontal.equals(lines[i])]
                    if matches:
                        duplicate = min(matches)
                        decision = "exact catalogue duplicate linked"
                    else:
                        for other, geometry in accepted.items():
                            if horizontal.bounds == geometry.bounds and horizontal.equals(geometry):
                                duplicate, decision = f"PN:{other}", "exact duplicate within park batch"
                                break
                    if decision != "exact duplicate within park batch":
                        if key in accepted:
                            raise ValueError(f"Several main GPX records for {key}")
                        accepted[key] = horizontal
                        elevation = "official GPX" if elevation_source == SOURCE else "Copernicus"
                        features.append({
                            "type": "Feature", "properties": {"id": key, "name": f"{label} · {park}", "length_km": round(km, 3)},
                            "geometry": mapping(track),
                        })
                        reviews[key] = {"use": "walking", "evidence": SOURCE, "multipart_checked": len(sections) > 1,
                                        "elevation_source": elevation_source}
                        if duplicate:
                            reviews[key]["equivalent_to"] = duplicate
                        else:
                            decision = "ready"
        audit.append((key, park, label, path.name, kml, elevation, decision, duplicate))
    out = args.output / "national-parks"
    out.with_suffix(".geojson.gz").write_bytes(gzip.compress(json.dumps(
        {"type": "FeatureCollection", "features": features}, ensure_ascii=False
    ).encode(), mtime=0))
    out.with_suffix(".review.json").write_text(json.dumps({
        "source_url": SOURCE, "attribution": CREDIT, "source_date": None, "routes": reviews,
    }, ensure_ascii=False, indent=2) + "\n")
    with (args.output / "national-parks-audit.csv").open("w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["id", "park", "name", "gpx", "kml", "elevation", "decision", "duplicate_of"])
        writer.writerows(audit)
    print("Parks:", sorted(park_ids), "route metadata:", len(metadata_by_id), "GPX:", len(audit))
    print(Counter(row[6] for row in audit))


if __name__ == "__main__":
    main()

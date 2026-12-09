"""Audit and bundle official IGN walking stages retaining source elevations."""
import argparse
from collections import Counter
import csv
import gzip
import json
import subprocess
from pathlib import Path
from itertools import pairwise

from shapely.geometry import MultiLineString, mapping

from recover_caminos_naturales import distance, profile_problem, projected
from sample_track_elevation import densify, smooth_heights


IGN = "https://nco.ign.es/server/rest/services/nco/"
NETWORKS = {
    "CS": ("CaminoSantiago", "camino-santiago", "FEAACS"),
    "CD": ("CaminoDelCid", "camino-cid", "Consorcio Camino del Cid"),
    "CG": ("CaminosGuadalupe", "caminos-guadalupe", "Red de Cooperación Caminos a Guadalupe"),
}


def stage(category, attrs):
    if category == "CS":
        prefix = "sde.datos_nco."
        path = attrs[prefix + "CST.id_camino"]
        number = attrs[prefix + "CST.id_etapa"]
        return (f"{path}-{number}", attrs[prefix + "cst_camino.nombre"], attrs[prefix + "CST.nombre"],
                attrs[prefix + "CST.longitud"], attrs[prefix + "cst_pais.id_pais"])
    if category == "CD":
        return attrs["id"], attrs["n_ruta"], attrs["n_etapa"], attrs["longitud"], "ES"
    return attrs["id_camino_id_etapa"], attrs["nombre_camino"], attrs["nombre"], attrs["longitud"], "ES"


def raster_profile(paths, raster):
    if any(distance(a[:2], b[:2]) > 500 for line in paths for a, b in pairwise(line)):
        return None
    if any(distance(a[-1][:2], b[0][:2]) > 15 for a, b in pairwise(paths)):
        return None
    lines = [densify(line) for line in paths]
    points = [p for line in lines for p in line]
    result = subprocess.run(
        ["gdallocationinfo", "-valonly", "-wgs84", "-r", "bilinear", str(raster)],
        input="".join(f"{x} {y}\n" for x, y in points), capture_output=True, text=True, check=True,
    )
    heights = [float(z) for z in result.stdout.split()]
    if len(heights) != len(points) or any(not -100 <= z <= 4000 for z in heights):
        return None
    elevated = []
    cursor = 0
    for line in lines:
        values = smooth_heights(line, heights[cursor:cursor + len(line)])
        elevated.append([(*point, round(z, 2)) for point, z in zip(line, values, strict=True)])
        cursor += len(line)
    track = MultiLineString(elevated)
    return track if not profile_problem(track) else None


def prepare(category, source, output, raster):
    service, stem, owner = NETWORKS[category]
    url = f"{IGN}{service}/MapServer/1"
    records = json.loads((source / f"{service}-tracks.json").read_text())
    metadata = [stage(category, record["attributes"]) for record in records]
    keys = Counter(item[0] for item in metadata)
    features, reviews, audit = [], {}, []
    for record, (key, route, name, km, country) in zip(records, metadata, strict=True):
        elevation_source = url
        paths = (record.get("geometry") or {}).get("paths", [])
        if category == "CS" and str(country).upper() != "ES":
            decision = "outside Spain catalogue"
        elif not key or keys[key] != 1 or not name or not route:
            decision = "ambiguous or missing stage identity"
        elif not paths or any(len(line) < 2 for line in paths):
            decision = "missing line geometry"
        else:
            track = MultiLineString(paths)
            decision = profile_problem(track)
            if raster and decision in {"missing or invalid official elevation", "constant official elevation", "abrupt elevation jump"}:
                fallback = raster_profile(paths, raster)
                if fallback is not None:
                    track, decision = fallback, ""
                    elevation_source = "https://doi.org/10.5270/ESA-c5d3d65"
            if not decision and km and abs(projected(track).length - km * 1000) > max(200, km * 100):
                decision = "track and published stage lengths differ"
            if not decision:
                features.append({"type": "Feature", "properties": {
                    "id": key, "name": f"{route.title() if category == 'CD' else route} · {name}", "length_km": km,
                }, "geometry": mapping(track)})
                reviews[key] = {"use": "walking", "evidence": url, "multipart_checked": len(paths) > 1,
                                "elevation_source": elevation_source}
                decision = "validated official profile" if elevation_source == url else "validated Copernicus fallback"
        audit.append((key, route, name, country, len(paths), decision))
    with (output / f"{stem}-audit.csv").open("w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["stage_id", "route", "stage", "country", "sections", "decision"])
        writer.writerows(audit)
    if features:
        (output / f"{stem}.geojson.gz").write_bytes(gzip.compress(json.dumps(
            {"type": "FeatureCollection", "features": features}, ensure_ascii=False
        ).encode(), mtime=0))
        (output / f"{stem}.review.json").write_text(json.dumps({
            "source_url": url, "source_date": None, "elevation_source": url,
            "attribution": f"Derived from IGN/CNIG data by {owner}, CC BY 4.0",
            "routes": reviews,
        }, ensure_ascii=False, indent=2) + "\n")
    print(category, Counter(row[-1] for row in audit))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("categories", choices=NETWORKS, nargs="+")
    parser.add_argument("--raster", type=Path)
    args = parser.parse_args()
    for category in args.categories:
        prepare(category, args.source, args.output, args.raster)

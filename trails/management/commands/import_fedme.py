from trails.elevation_data import placeholder_profile
from collections import Counter
from datetime import date, datetime
from math import isfinite
from pathlib import Path

from django.contrib.gis.gdal import DataSource, GDALException, SpatialReference
from django.contrib.gis.geos import GEOSException, LineString, MultiLineString
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import URLValidator
from django.db import transaction

from trails.catalogue import route_code
from trails.models import Trail

SOURCE_URL = "https://centrodedescargas.cnig.es/CentroDescargas/senderos-fedme"
ELEVATION_FIELDS = (
    "track_ascent_m", "track_descent_m", "track_elevation_min_m", "track_elevation_max_m",
)


def point_elevations(lines):
    segments = []
    for line in lines:
        heights = [point[2] for point in line if len(point) == 3]
        if len(heights) != len(line) or any(not -200 <= z <= 4000 for z in heights):
            return []
        segments.append(heights)
    return [] if placeholder_profile(segments) else segments


def elevation_summary(segments):
    if not segments:
        return (None,) * len(ELEVATION_FIELDS)
    ascent = descent = 0
    for heights in segments:
        for previous, current in zip(heights, heights[1:]):
            delta = current - previous
            ascent += max(0, delta)
            descent += max(0, -delta)
    return round(ascent), round(descent), round(min(map(min, segments))), round(max(map(max, segments)))


def source_date(value):
    if isinstance(value, date):
        return value
    if value:
        return datetime.strptime(str(value)[:8], "%Y%m%d").date()
    return None


class Command(BaseCommand):
    help = "Validate and upsert a FEDME GeoJSON or shapefile snapshot, using Z coordinates where available."

    def add_arguments(self, parser):
        parser.add_argument("archive", type=Path)
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--source-url", default=SOURCE_URL, help="Publisher URL for this snapshot.")

    def handle(self, *args, **options):
        path = options["archive"].resolve()
        if not path.is_file():
            raise CommandError(f"File does not exist: {path}")
        prefixes = {".zip": "/vsizip/", ".gz": "/vsigzip/"}
        dataset_path = f"{prefixes.get(path.suffix.lower(), '')}{path}"
        source_url = options["source_url"]
        try:
            URLValidator(schemes=["http", "https"])(source_url)
        except ValidationError as error:
            raise CommandError("--source-url must be an HTTP or HTTPS URL.") from error
        if len(source_url) > Trail._meta.get_field("source_url").max_length:
            raise CommandError("--source-url exceeds the database field length.")
        try:
            rows = self.read_rows(DataSource(dataset_path), source_url)
        except (GDALException, GEOSException, ValueError, OverflowError) as error:
            raise CommandError(str(error)) from error
        counts = Counter(row.category for row in rows)
        self.stdout.write(f"Validated {len(rows)} records ({dict(counts)}).")
        if options["dry_run"]:
            return
        with transaction.atomic():
            Trail.objects.bulk_create(
                rows, batch_size=250, update_conflicts=True, unique_fields=["source_id"],
                update_fields=[
                    "name", "category", "geometry", "published_length_m", "route_code",
                    "source_url", "source_date", "attribution", "track_point_elevations_m",
                    *ELEVATION_FIELDS,
                ],
            )
        self.stdout.write(self.style.SUCCESS(f"Upserted {len(rows)} records."))

    def read_rows(self, dataset, source_url):
        rows = []
        seen = set()
        for layer in dataset:
            fields = {name.lower(): name for name in layer.fields}
            missing = {"id", "nombre", "tipo"} - fields.keys()
            if missing or layer.srs is None:
                raise CommandError(f"{layer.name}: missing CRS or fields {sorted(missing)}.")
            for feature in layer:
                values = {key: feature.get(name) for key, name in fields.items()}
                identifier = str(values["id"] or "").strip().upper().replace("-", "_")
                name = str(values["nombre"] or "").strip()
                category = str(values["tipo"] or "").strip().upper()
                if (
                    not identifier or len(identifier) > 100 or identifier in seen
                    or not name or len(name) > 300 or category not in (Trail.Category.GR, Trail.Category.PR, Trail.Category.SL)
                ):
                    raise CommandError(f"{layer.name}, feature {feature.fid}: invalid or duplicate trail metadata.")
                geom = feature.geom
                geom.srs = layer.srs
                geom.transform(SpatialReference(4326))
                linework = geom.geos
                if linework.geom_type == "LineString":
                    linework = MultiLineString(linework, srid=4326)
                if linework.geom_type != "MultiLineString" or linework.empty:
                    raise CommandError(f"{identifier}: invalid line geometry.")
                # Drop collapsed components before calculating statistics or storing the 2D track.
                lines = [line for line in linework.coords if len({point[:2] for point in line}) > 1]
                geometry = MultiLineString(*(
                    LineString([point[:2] for point in line]) for line in lines
                ), srid=4326)
                if geometry.empty or not geometry.valid:
                    raise CommandError(f"{identifier}: invalid line geometry.")
                west, south, east, north = geometry.extent
                if not (-180 <= west <= east <= 180 and -90 <= south <= north <= 90):
                    raise CommandError(f"{identifier}: coordinates outside WGS84 bounds.")
                length = values.get("longitud")
                length = float(length) if length not in (None, "") else None
                if length is not None and (not isfinite(length) or length <= 0):
                    raise CommandError(f"{identifier}: invalid published length.")
                seen.add(identifier)
                elevations = point_elevations(lines)
                rows.append(Trail(
                    source_id=identifier, route_code=route_code(identifier),
                    name=name, category=category, geometry=geometry,
                    published_length_m=round(length * 1000) if length is not None else None,
                    source_url=source_url, source_date=source_date(values.get("fecha_edi")),
                    attribution="Obra derivada de FEDME 2020-2026 CC-BY 4.0 FEDME",
                    track_point_elevations_m=elevations,
                    **dict(zip(ELEVATION_FIELDS, elevation_summary(elevations))),
                ))
        if not rows:
            raise CommandError("The dataset contains no trail records.")
        return rows

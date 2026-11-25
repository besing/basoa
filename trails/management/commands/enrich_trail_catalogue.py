import json
from pathlib import Path

from django.contrib.gis.geos import GEOSGeometry, MultiPolygon
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from trails.catalogue import route_code
from trails.models import Province, Trail


class Command(BaseCommand):
    help = "Load one IGN province snapshot and enrich the complete FEDME catalogue."

    def add_arguments(self, parser):
        parser.add_argument("boundaries", type=Path)
        parser.add_argument("--elevations", type=Path, help="Matching FEDME ArcGIS snapshot with Z coordinates.")

    @transaction.atomic
    def handle(self, *args, **options):
        try:
            features = json.loads(options["boundaries"].read_text())["features"]
            provinces = []
            for feature in features:
                props = feature["properties"]
                if props["CODINE_PRO"] is None and props["CODINE_CCAA"] is None:
                    # IGN includes an extra feature for territories without an assigned province.
                    continue
                boundary = GEOSGeometry(json.dumps(feature["geometry"]), srid=4326)
                if boundary.geom_type == "Polygon":
                    boundary = MultiPolygon(boundary, srid=4326)
                if boundary.geom_type != "MultiPolygon":
                    raise ValueError("Expected IGN polygon boundaries.")
                provinces.append(Province(
                    code=str(props["CODINE_PRO"]).zfill(2),
                    name=props["NAMEUNIT"],
                    community_code=str(props["CODINE_CCAA"]).zfill(2),
                    community=props["Comunidad_Autónoma"],
                    boundary=boundary,
                ))
            if len(provinces) < 52 or len({p.code for p in provinces}) != len(provinces):
                raise ValueError("Expected a complete national layer with unique province codes.")
        except (KeyError, OSError, TypeError, ValueError) as error:
            raise CommandError(f"Invalid IGN boundary snapshot: {error}") from error

        Province.objects.bulk_create(
            provinces, update_conflicts=True, unique_fields=["code"],
            update_fields=["name", "community_code", "community", "boundary"],
        )
        updates = []
        for trail in Trail.objects.only("id", "source_id", "route_code").iterator():
            code = route_code(trail.source_id)
            if trail.route_code != code:
                trail.route_code = code
                updates.append(trail)
        Trail.objects.bulk_update(updates, ["route_code"], batch_size=500)
        # The imported geometry is WGS84. The first point gives the trail's start
        # province, including for a GR that crosses multiple boundaries.
        with connection.cursor() as cursor:
            cursor.execute("""
                UPDATE trails_trail AS trail
                SET start_province_id = (
                    SELECT province.code FROM trails_province AS province
                    WHERE ST_Covers(province.boundary, ST_StartPoint(ST_GeometryN(trail.geometry, 1)))
                    ORDER BY province.code LIMIT 1
                )
            """)
        if options["elevations"]:
            self.store_elevations(options["elevations"])
        covered = Trail.objects.filter(start_province__isnull=False).count()
        total = Trail.objects.count()
        self.stdout.write(f"Assigned start province and community for {covered}/{total} trails.")
        self.stdout.write(f"Stored route codes for {Trail.objects.exclude(route_code='').count()}/{total} trails.")

    def store_elevations(self, filename):
        fields = ["track_ascent_m", "track_descent_m", "track_elevation_min_m", "track_elevation_max_m"]
        try:
            features = json.loads(filename.read_text())["features"]
            paths = {
                f["properties"]["id"].strip().upper().replace("-", "_"): f["geometry"]["coordinates"]
                for f in features
            }
        except (KeyError, OSError, TypeError, ValueError) as error:
            raise CommandError(f"Invalid elevation snapshot: {error}") from error
        updates = []
        covered = 0
        for trail in Trail.objects.only("id", "source_id", "geometry").iterator(chunk_size=200):
            values = elevation_summary(trail.geometry.coords, paths.get(trail.source_id, []))
            if values:
                covered += 1
            for field, value in zip(fields, values or (None,) * len(fields)):
                setattr(trail, field, value)
            updates.append(trail)
            if len(updates) == 500:
                Trail.objects.bulk_update(updates, fields)
                updates.clear()
        Trail.objects.bulk_update(updates, fields)
        self.stdout.write(f"Stored matching track elevations for {covered}/{Trail.objects.count()} trails.")


def elevation_summary(displayed, source):
    source = [line for line in source if len({tuple(point[:2]) for point in line}) > 1]
    if len(displayed) != len(source) or not source:
        return None
    ascent = descent = 0
    elevations = []
    for xy, xyz in zip(displayed, source):
        if len(xy) != len(xyz):
            return None
        for (lon, lat), point in zip(xy, xyz):
            if (
                len(point) != 3 or not -200 <= point[2] <= 4000
                or abs(lon - point[0]) > 1e-9 or abs(lat - point[1]) > 1e-9
            ):
                return None
            elevations.append(point[2])
        for previous, current in zip(xyz, xyz[1:]):
            delta = current[2] - previous[2]
            ascent += max(0, delta)
            descent += max(0, -delta)
    if not any(elevations):
        return None
    return round(ascent), round(descent), round(min(elevations)), round(max(elevations))

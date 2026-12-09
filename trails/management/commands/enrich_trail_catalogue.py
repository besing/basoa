import gzip
import json
from pathlib import Path

from django.contrib.gis.geos import GEOSGeometry, MultiPolygon
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from trails.catalogue import route_code
from trails.models import Province, Trail


def read_features(path):
    open_snapshot = gzip.open if path.suffix == ".gz" else open
    with open_snapshot(path, "rt", encoding="utf-8") as snapshot:
        return json.load(snapshot)["features"]


class Command(BaseCommand):
    help = "Load one IGN province snapshot and enrich the complete FEDME catalogue."

    def add_arguments(self, parser):
        parser.add_argument("boundaries", type=Path)

    @transaction.atomic
    def handle(self, *args, **options):
        try:
            features = read_features(options["boundaries"])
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
        for trail in Trail.objects.filter(category__in=["GR", "PR", "SL"]).only("id", "source_id", "route_code").iterator():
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
        covered = Trail.objects.filter(start_province__isnull=False).count()
        total = Trail.objects.count()
        self.stdout.write(f"Assigned start province and community for {covered}/{total} trails.")
        self.stdout.write(f"Stored route codes for {Trail.objects.exclude(route_code='').count()}/{total} trails.")

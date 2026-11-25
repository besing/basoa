from django.contrib.gis.db.models.functions import Length
from django.contrib.gis.geos import Point
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from trails.models import Outing, Trail
from trails.views import active_notices

BILBAO = (-2.935, 43.263)
REGISTRY_URL = "https://bmf-fvm.org/senderos/senderos-pr/"
# PR-BI 33 has a published closure. The PR-BI 34 and 220 tracks
# differ materially in length from the itineraries in the federation register.
EXCLUDED_IDS = ["PRBI0033_00E000_0", "PRBI0034_00E000_0", "PRBI0220_00E000_0"]


class Command(BaseCommand):
    help = "Add single-track FEDME loops near Bilbao or across the catalogue."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=8)
        parser.add_argument("--nationwide", action="store_true", help="Prepare all eligible loops for nearby search.")
        parser.add_argument("--dry-run", action="store_true")

    @transaction.atomic
    def handle(self, *args, **options):
        limit = options["limit"]
        nationwide = options["nationwide"]
        if limit < 1:
            raise CommandError("--limit must be at least 1.")
        closed = list(active_notices().values_list("trail_id", flat=True))
        with connection.cursor() as cursor:
            cursor.execute("""
                WITH loops AS (
                    SELECT id, ST_GeometryN(geometry, 1) AS line
                    FROM trails_trail
                    WHERE category IN ('PR', 'SL')
                      AND (%s OR start_province_id = '48')
                      AND route_code <> ''
                      AND track_ascent_m IS NOT NULL
                      AND published_length_m BETWEEN 2500 AND 15500
                      AND ST_NumGeometries(geometry) = 1
                      AND source_id <> ALL(%s)
                      AND id <> ALL(%s)
                ), distances AS (
                    SELECT id, ST_Distance(
                        ST_StartPoint(line)::geography,
                        ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography
                    ) AS distance
                    FROM loops
                    WHERE ST_IsClosed(line)
                )
                SELECT id FROM distances WHERE %s OR distance <= 50000
                ORDER BY distance, id LIMIT %s
            """, [nationwide, EXCLUDED_IDS, closed, *BILBAO, nationwide, None if nationwide else limit])
            ids = [row[0] for row in cursor.fetchall()]
        trails = Trail.objects.filter(pk__in=ids).only(
            "name", "geometry", "route_code", "start_province_id",
        ).annotate(length=Length("geometry"))
        if not options["dry_run"]:
            trails = trails.order_by("pk").select_for_update()
        trails = trails.in_bulk()
        existing = set(Outing.objects.filter(trail_id__in=ids).values_list("trail_id", flat=True))
        new_outings = []
        for pk in ids:
            trail = trails[pk]
            start = Point(*trail.geometry[0][0], srid=4326)
            name = trail.name.partition(". ")[2] or trail.name
            self.stdout.write(f"{trail.route_code} · {name} · {trail.length.km:.2f} km")
            if not options["dry_run"] and pk not in existing:
                new_outings.append(Outing(
                    trail=trail, name=name, geometry=trail.geometry, walking_start=start,
                    walking_length_m=round(trail.length.m),
                    return_plan="Follow the loop back to the walking start.",
                    registry_url=REGISTRY_URL if trail.start_province_id == "48" else "",
                ))
        Outing.objects.bulk_create(new_outings, batch_size=250)
        self.stdout.write(f"{len(ids)} candidates checked, {len(new_outings)} new outings.")

from django.contrib.gis.db.models.functions import Length
from django.contrib.gis.geos import Point
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from trails.management.commands.load_bilbao_pilot import PILOT_LOOPS, REGISTRY_URL
from trails.models import Outing, Trail
from trails.views import active_notices

BILBAO = (-2.935, 43.263)
# PR-BI 33 has a published closure. The PR-BI 34 and 220 tracks
# differ materially in length from the itineraries in the federation register.
EXCLUDED_IDS = [*PILOT_LOOPS, "PRBI0033_00E000_0", "PRBI0034_00E000_0", "PRBI0220_00E000_0"]


class Command(BaseCommand):
    help = "Add a repeatable shortlist of single-track FEDME loops near Bilbao."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=8)
        parser.add_argument("--dry-run", action="store_true")

    @transaction.atomic
    def handle(self, *args, **options):
        limit = options["limit"]
        if limit < 1:
            raise CommandError("--limit must be at least 1.")
        closed = list(active_notices().values_list("trail_id", flat=True))
        with connection.cursor() as cursor:
            cursor.execute("""
                WITH loops AS (
                    SELECT id, ST_GeometryN(geometry, 1) AS line
                    FROM trails_trail
                    WHERE category IN ('PR', 'SL')
                      AND start_province_id = '48'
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
                SELECT id FROM distances WHERE distance <= 35000
                ORDER BY distance, id LIMIT %s
            """, [EXCLUDED_IDS, closed, *BILBAO, limit])
            ids = [row[0] for row in cursor.fetchall()]
        trails = Trail.objects.filter(pk__in=ids).annotate(length=Length("geometry"))
        if not options["dry_run"]:
            trails = trails.order_by("pk").select_for_update()
        trails = trails.in_bulk()
        created = 0
        for pk in ids:
            trail = trails[pk]
            start = Point(*trail.geometry[0][0], srid=4326)
            name = trail.name.partition(". ")[2] or trail.name
            self.stdout.write(f"{trail.route_code} · {name} · {trail.length.km:.2f} km")
            if not options["dry_run"] and not Outing.objects.filter(trail=trail).exists():
                Outing.objects.create(
                    trail=trail, name=name, geometry=trail.geometry, walking_start=start,
                    walking_length_m=round(trail.length.m),
                    return_plan="Follow the loop back to the walking start.",
                    registry_url=REGISTRY_URL,
                )
                created += 1
        self.stdout.write(f"{len(ids)} candidates checked, {created} new outings.")

from datetime import date

from django.contrib.gis.db.models.functions import Length
from django.contrib.gis.geos import Point
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from trails.models import AccessNotice, Outing, Trail

REGISTRY_URL = "https://bmf-fvm.org/senderos/senderos-pr/"
PILOT_LOOPS = {
    "PRBI0254_00E000_0": {
        "name": "Larrabideak",
        "description": "An outing from Larrabetzu through farm country and the village of Goikoelexalde.",
        "return_plan": "Follow the loop back to the walking start in Larrabetzu.",
        "duration_label": "2 h 45 min",
        "difficulty": "MIDE terrain 2/5 · effort 2/5",
        "surface": "Mixed asphalt and paths",
        "guide_url": "https://rutas.elcorreo.com/monte/larrabideak-783.html",
        "ascent_m": 376, "descent_m": 376, "elevation_min_m": 69, "elevation_max_m": 297,
        "object_id": 1779, "point_count": 500,
    },
    "PRBI0016_00E000_0": {
        "name": "Caminos de ayer, caminantes de hoy",
        "description": "A loop through Arrigorriaga and Ugao-Miraballes, passing Mendikosolo, Abrisketa and remains of the Iron Belt.",
        "return_plan": "Follow the loop back to the walking start in Arrigorriaga.",
        "duration_label": "3 h 45 min",
        "difficulty": "MIDE terrain 2/5 · effort 3/5",
        "surface": "Mixed asphalt and paths",
        "guide_url": "https://rutas.elcorreo.com/monte/arrigorriaga-793.html",
        "ascent_m": 553, "descent_m": 553, "elevation_min_m": 53, "elevation_max_m": 323,
        "object_id": 1535, "point_count": 343,
    },
}
CLOSURE_ID = "PRBI0080_00E000_0"
CLOSURE_URL = "https://bmf-fvm.org/cierre-temporal-del-sendero-pr-bi-80-conociendo-el-entorno-de-urkiola/"


class Command(BaseCommand):
    help = "Add the Bilbao pilot outings and the documented Urkiola closure notice."

    @transaction.atomic
    def handle(self, *args, **options):
        identifiers = {*PILOT_LOOPS, CLOSURE_ID}
        trails = {
            trail.source_id: trail
            for trail in Trail.objects.annotate(length_m=Length("geometry"))
            .filter(source_id__in=identifiers)
        }
        if trails.keys() != identifiers:
            raise CommandError("Import the FEDME ArcGIS snapshot first.")
        for identifier, metadata in PILOT_LOOPS.items():
            trail = trails[identifier]
            lines = trail.geometry
            if len(lines) != 1 or not lines[0].closed or trail.length_m is None:
                raise CommandError(f"{identifier} must be a single closed line.")
            # Elevations were calculated from the ordered 3D points in the audited ArcGIS snapshot.
            if lines[0].num_points != metadata["point_count"] or trail.source_date != date(2020, 9, 23):
                raise CommandError(f"{identifier}: check the pilot metadata against this version of the track.")
            values = {key: value for key, value in metadata.items() if key not in ("object_id", "point_count")}
            name = values.pop("name")
            Outing.objects.update_or_create(
                trail=trail,
                name=name,
                defaults={
                    **values,
                    "registry_url": REGISTRY_URL,
                    "elevation_source": f"https://services1.arcgis.com/nCKYwcSONQTkPA4K/ArcGIS/rest/services/SenderosFEDME/FeatureServer/0/{metadata['object_id']}",
                    "geometry": lines,
                    "walking_start": Point(*lines[0][0], srid=4326),
                    "walking_length_m": round(trail.length_m.m),
                },
            )
        AccessNotice.objects.get_or_create(
            trail=trails[CLOSURE_ID],
            source_url=CLOSURE_URL,
            defaults={
                "authority": "Federación Vizcaína de Montaña",
                "summary": "Temporary closure for forestry work until the trail is restored.",
                "starts_on": date(2026, 10, 30),
                "checked_on": date(2026, 11, 24),
            },
        )
        self.stdout.write(self.style.SUCCESS("Two Bilbao pilot loops and the Urkiola notice are available."))

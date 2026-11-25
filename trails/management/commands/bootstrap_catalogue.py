from pathlib import Path

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction


DATA_DIRECTORY = Path(__file__).resolve().parents[3] / "assets" / "data"
FEDME_SOURCE = "https://services1.arcgis.com/nCKYwcSONQTkPA4K/ArcGIS/rest/services/SenderosFEDME/FeatureServer/0"


class Command(BaseCommand):
    help = "Migrate the database and load the bundled FEDME catalogue and eligible outings."

    def handle(self, *args, **options):
        call_command("migrate", interactive=False, stdout=self.stdout)
        with transaction.atomic():
            call_command(
                "import_fedme",
                str(DATA_DIRECTORY / "fedme-track-elevations.geojson.gz"),
                source_url=FEDME_SOURCE,
                stdout=self.stdout,
            )
            call_command(
                "enrich_trail_catalogue",
                str(DATA_DIRECTORY / "ign-provinces.geojson.gz"),
                stdout=self.stdout,
            )
            call_command("add_bilbao_loops", "--nationwide", stdout=self.stdout)

from pathlib import Path

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction


DATA_DIRECTORY = Path(__file__).resolve().parents[3] / "assets" / "data"
FEDME_SOURCE = "https://services1.arcgis.com/nCKYwcSONQTkPA4K/ArcGIS/rest/services/SenderosFEDME/FeatureServer/0"
TRAIL_NETWORKS = (
    ("CN", "caminos-naturales"), ("CN", "caminos-naturales-recovered"),
    ("VV", "vias-verdes"), ("VV", "vias-verdes-ign"),
    ("VV", "vias-verdes-ffe"), ("VV", "vias-verdes-cnig"),
    ("CS", "camino-santiago"), ("CD", "camino-cid"),
    ("CG", "caminos-guadalupe"), ("PN", "national-parks"),
)


class Command(BaseCommand):
    help = "Load the bundled FEDME catalogue and optionally a reviewed trail-network bundle."

    def add_arguments(self, parser):
        parser.add_argument("--trail-networks-dir", type=Path, help="Directory holding the extracted trail-network bundle.")

    def handle(self, *args, **options):
        imports = []
        if (directory := options["trail_networks_dir"]) is not None:
            for network, name in TRAIL_NETWORKS:
                snapshot = directory / f"{name}.geojson.gz"
                review = directory / f"{name}.review.json"
                for path in (snapshot, review):
                    if not path.is_file():
                        raise CommandError(f"Missing trail-network release file: {path}")
                imports.append((network, snapshot, review))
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
            call_command("sync_catalogue_outings", stdout=self.stdout)
            for network, snapshot, review in imports:
                call_command(
                    "import_trail_network", network, str(snapshot), review=review, stdout=self.stdout,
                )

import re

from django.core.management.base import BaseCommand, CommandError

from basoa.catalogue.models import CatalogueRelease


class Command(BaseCommand):
    help = "Record a verified catalogue release in the connected database."

    def add_arguments(self, parser):
        parser.add_argument("version")

    def handle(self, *args, **options):
        version = options["version"]
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", version):
            raise CommandError("Use 1–64 letters, numbers, dots, underscores or hyphens, starting with a letter or number.")

        _, created = CatalogueRelease.objects.get_or_create(version=version)
        if created:
            self.stdout.write(self.style.SUCCESS(f"Recorded catalogue release {version}."))
        else:
            self.stdout.write(f"Catalogue release {version} was already recorded.")

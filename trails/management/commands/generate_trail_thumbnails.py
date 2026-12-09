import json
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

from django.core.management.base import BaseCommand, CommandError

from trails.models import Outing
from trails.thumbnails import render_thumbnail


def write_if_changed(path, content):
    if path.exists() and path.read_text(encoding="utf-8") == content:
        return
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(content)
            handle.close()
            temporary.chmod(0o644)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


class Command(BaseCommand):
    help = "Generate release-ready SVG thumbnails from published outing geometry."

    def add_arguments(self, parser):
        parser.add_argument("output_directory", type=Path)
        parser.add_argument("--source-id", action="append", help="Limit to this source ID. Repeat as needed.")

    def handle(self, *args, **options):
        output = options["output_directory"]
        requested_ids = set(options["source_id"] or [])
        outings = Outing.objects.order_by("trail__source_id").values_list(
            "trail__source_id", "geometry", "walking_start",
        )
        if requested_ids:
            outings = outings.filter(trail__source_id__in=requested_ids)
            missing = requested_ids - set(outings.values_list("trail__source_id", flat=True))
            if missing:
                raise CommandError(f"No published outing for: {', '.join(sorted(missing))}")

        output.mkdir(parents=True, exist_ok=True)
        thumbnails = {}
        for source_id, geometry, start in outings.iterator(chunk_size=100):
            try:
                svg = render_thumbnail(geometry, start)
            except ValueError as exc:
                raise CommandError(f"{source_id}: {exc}") from exc
            filename = f"{sha256(svg.encode('utf-8')).hexdigest()}.svg"
            write_if_changed(output / filename, svg)
            thumbnails[source_id] = filename

        # A scoped build has its own manifest. Keep the full release manifest intact.
        manifest = "selection.json" if requested_ids else "thumbnails.json"
        write_if_changed(output / manifest, json.dumps(thumbnails, ensure_ascii=False, indent=2) + "\n")
        self.stdout.write(f"Generated {len(thumbnails)} trail thumbnails in {output} ({manifest}).")

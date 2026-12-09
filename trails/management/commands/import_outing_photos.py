"""Install explicitly reviewed photo selections after media delivery is verified."""
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlparse
from urllib.request import urlopen

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from trails.api.serializers import OutingPhotoSerializer
from trails.models import Outing


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser):
        parser.add_argument("manifest", type=Path)
        parser.add_argument("approvals", type=Path)
        parser.add_argument("--media-base", required=True)
        parser.add_argument("--local", action="store_true", help="Allow loopback HTTP in debug mode")
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        base = options["media_base"].rstrip("/")
        parsed = urlparse(base)
        local_http = (
            options["local"] and settings.DEBUG
            and parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
        )
        if (
            (parsed.scheme != "https" and not local_http) or not parsed.hostname
            or parsed.query or parsed.fragment or parsed.username is not None
        ):
            raise CommandError("Supply an HTTPS media base URL, or use --local for loopback HTTP in debug mode")
        manifest = {entry["id"]: entry for entry in json.loads(options["manifest"].read_text())}
        approvals = json.loads(options["approvals"].read_text())
        updates, verified = {}, set()
        for source_id, keys in approvals.items():
            if not isinstance(keys, list) or len(keys) > 4 or len(set(keys)) != len(keys):
                raise CommandError(f"Invalid approvals for {source_id}")
            if not keys:
                continue
            candidates = {photo["key"]: photo for photo in manifest.get(source_id, {}).get("photos", [])}
            photos = []
            for key in keys:
                if not re.fullmatch(r"[a-f0-9]{64}\.webp", key) or key not in candidates:
                    raise CommandError(f"Unknown approved image for {source_id}")
                photo = candidates[key]
                if min(photo["width"], photo["height"]) != 1000:
                    raise CommandError(f"Unexpected image dimensions for {key}")
                source = photo["url"]
                license_url = photo["license_url"]
                if urlparse(source).netloc != "commons.wikimedia.org" or urlparse(source).scheme != "https":
                    raise CommandError(f"Invalid Commons attribution URL for {key}")
                if license_url and urlparse(license_url).scheme not in {"https", "http"}:
                    raise CommandError(f"Invalid licence URL for {key}")
                url = f"{base}/{key}"
                if options["apply"] and key not in verified:
                    try:
                        with urlopen(url, timeout=20) as response:
                            data = response.read(photo["bytes"] + 1)
                        if hashlib.sha256(data).hexdigest() != photo["sha256"]:
                            raise CommandError(f"Hosted file does not match processed output: {key}")
                    except OSError as error:
                        raise CommandError(f"Cannot verify hosted image {key}: {error}") from error
                    verified.add(key)
                serializer = OutingPhotoSerializer(data={
                    "url": url, "source_url": source,
                    "caption": photo["title"].removeprefix("File:").rsplit(".", 1)[0].replace("_", " "),
                    "author": photo["author"], "license": photo["license"],
                    "license_url": license_url, "capture_date": photo.get("capture_date") or "",
                    "width": photo["width"], "height": photo["height"],
                })
                if not serializer.is_valid():
                    raise CommandError(str(serializer.errors))
                photos.append(serializer.validated_data)
            updates[source_id] = photos
        outings = Outing.objects.filter(trail__source_id__in=updates).select_related("trail")
        records = list(outings)
        if len(records) != len(updates):
            raise CommandError("Some approved source IDs are missing from the target database")
        if options["apply"]:
            with transaction.atomic():
                for outing in records:
                    outing.photos = updates[outing.trail.source_id]
                Outing.objects.bulk_update(records, ["photos"], batch_size=200)
        self.stdout.write(f"{'Imported' if options['apply'] else 'Validated'} {len(records)} outing selections")

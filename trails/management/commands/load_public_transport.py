from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from trails.transport.snapshot import publish, read_snapshot


class Command(BaseCommand):
    help = 'Validate and atomically load a locally built transport snapshot into this database.'

    def add_arguments(self, parser):
        parser.add_argument('snapshot', type=Path)
        parser.add_argument('--dry-run', action='store_true')

    def handle(self, *args, **options):
        try:
            snapshot = read_snapshot(options['snapshot'])
            missing_only = snapshot.get('missing_only', False)
            metadata = None if missing_only else {k: v for k, v in snapshot.items() if k != 'outings'}
            count = publish(snapshot['outings'], dry_run=options['dry_run'],
                            metadata=metadata, missing_only=missing_only)
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise CommandError(str(error)) from error
        self.stdout.write(f"{count} outings {'validated' if options['dry_run'] else 'published'}")

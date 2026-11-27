# Backwards-compatible command name; all catalogue routes are now included.
from trails.management.commands.sync_catalogue_outings import Command as SyncCommand


class Command(SyncCommand):
    def add_arguments(self, parser):
        super().add_arguments(parser)
        parser.add_argument('--nationwide', action='store_true', help='Retained for compatibility; sync is always nationwide.')
        parser.add_argument('--limit', type=int, help='Retained for compatibility; no catalogue limit is applied.')

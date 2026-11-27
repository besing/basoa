from django.contrib.gis.db.models.functions import Length
from django.contrib.gis.geos import Point
from django.core.management.base import BaseCommand
from django.db import transaction
from trails.models import Outing, Trail


class Command(BaseCommand):
    help = 'Synchronize every imported trail to a complete catalogue outing.'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true')

    @transaction.atomic
    def handle(self, *args, **options):
        created = updated = 0
        for trail in Trail.objects.select_for_update().annotate(length=Length('geometry')).order_by('pk'):
            shape = 'unknown' if len(trail.geometry) != 1 else ('circular' if trail.geometry[0].closed else 'linear')
            flags = []
            if trail.track_ascent_m is None:
                flags.append('Elevation unavailable')
            if len(trail.geometry) > 1:
                flags.append('Multiple track sections')
            if not trail.route_code:
                flags.append('Route code unavailable')
            if trail.published_length_m is None:
                flags.append('Published length unavailable')
            if trail.source_id in {'PRBI0033_00E000_0', 'PRBI0034_00E000_0', 'PRBI0220_00E000_0'}:
                flags.append('Route data needs review')
            defaults = dict(name=trail.name.partition('. ')[2] or trail.name,
                geometry=trail.geometry, walking_start=Point(*trail.geometry[0][0], srid=4326),
                walking_length_m=round(trail.length.m), route_shape=shape, quality_flags=flags,
                return_plan='Follow the loop back to the start.' if shape == 'circular' else 'Full source track. Plan access and return separately.')
            if options['dry_run']:
                created += not Outing.objects.filter(trail=trail).exists()
                continue
            outing, new = Outing.objects.get_or_create(trail=trail, defaults=defaults)
            if new:
                created += 1
            else:
                for field in ('geometry', 'walking_start', 'walking_length_m', 'route_shape', 'quality_flags'):
                    setattr(outing, field, defaults[field])
                outing.save(update_fields=['geometry', 'walking_start', 'walking_length_m', 'route_shape', 'quality_flags'])
                updated += 1
        self.stdout.write(f'{created} new outings; {updated} existing outings enriched.')

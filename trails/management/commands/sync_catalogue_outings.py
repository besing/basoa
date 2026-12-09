from django.contrib.gis.db.models.functions import Length
from django.contrib.gis.geos import Point
from django.core.management.base import BaseCommand
from django.db import transaction
from trails.models import Outing, Trail
from trails.route_shape import returns_to_trailhead


CIRCULAR_RETURN_PLAN = 'The mapped route ends within 500 m of the trailhead.'
LINEAR_RETURN_PLAN = 'Full source track. Plan access and return separately.'


class Command(BaseCommand):
    help = 'Synchronize every imported trail to a complete catalogue outing.'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true')
        parser.add_argument('--source-id', action='append', dest='source_ids')

    @transaction.atomic
    def handle(self, *args, **options):
        created = updated = 0
        trails = (Trail.objects.filter(equivalent_to__isnull=True)
                  .select_for_update().annotate(length=Length('geometry')).order_by('pk'))
        if options['source_ids']:
            trails = trails.filter(source_id__in=options['source_ids'])
        for trail in trails:
            shape = 'circular' if returns_to_trailhead(trail.geometry) else 'linear'
            flags = []
            if trail.track_ascent_m is None:
                flags.append('Elevation unavailable')
            if len(trail.geometry) > 1:
                flags.append('Multiple track sections')
            if trail.category in {'GR', 'PR', 'SL'} and not trail.route_code:
                flags.append('Route code unavailable')
            if trail.published_length_m is None:
                flags.append('Published length unavailable')
            if trail.source_id in {'PRBI0033_00E000_0', 'PRBI0034_00E000_0', 'PRBI0220_00E000_0'}:
                flags.append('Route data needs review')
            name = trail.name
            if trail.category in {'GR', 'PR', 'SL'}:
                name = trail.name.partition('. ')[2] or trail.name
            defaults = dict(name=name,
                geometry=trail.geometry, walking_start=Point(*trail.geometry[0][0], srid=4326),
                walking_length_m=round(trail.length.m), route_shape=shape, quality_flags=flags,
                return_plan=CIRCULAR_RETURN_PLAN if shape == 'circular' else LINEAR_RETURN_PLAN)
            if options['dry_run']:
                created += not Outing.objects.filter(trail=trail).exists()
                continue
            outing, new = Outing.objects.get_or_create(trail=trail, defaults=defaults)
            if new:
                created += 1
            else:
                fields = ['geometry', 'walking_start', 'walking_length_m', 'route_shape', 'quality_flags']
                if outing.return_plan in (CIRCULAR_RETURN_PLAN, LINEAR_RETURN_PLAN, 'Follow the loop back to the start.'):
                    fields.append('return_plan')
                for field in fields:
                    setattr(outing, field, defaults[field])
                outing.save(update_fields=fields)
                updated += 1
        self.stdout.write(f'{created} new outings; {updated} existing outings enriched.')

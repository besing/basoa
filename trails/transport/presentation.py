from datetime import date, timedelta
from django.db.models import CharField, F, Func, Q
from django.db.models.fields.json import KeyTextTransform
from django.utils import timezone
from trails.models import TransportCatalogue
from .snapshot import summary


def with_transport_hash(queryset):
    return queryset.annotate(
        transport_geometry_hash=Func(Func(F('geometry'), function='ST_AsEWKB'), function='MD5', output_field=CharField()),
        transport_snapshot_hash=KeyTextTransform('geometry_hash', 'public_transport'))


def filter_transport(queryset):
    return queryset.filter(transport_snapshot_hash=F('transport_geometry_hash')).filter(
        Q(public_transport__service_verification='unverified', public_transport__stop_count__gt=0)
        | Q(public_transport__qualification_dates__contains=[timezone.localdate().isoformat()]))


def outing_transport(outing, detail=False):
    payload = outing.public_transport
    if payload and payload.get('geometry_hash') != outing.transport_geometry_hash:
        return dict(status='outdated', service_verification='unknown', stop_count=0, modes=[], checked_at=payload.get('checked_at'), **({'stops': []} if detail else {}))
    return summary(payload, detail=detail)


def catalogue_status():
    metadata = TransportCatalogue.objects.filter(pk='active').values_list('metadata', flat=True).first()
    if not metadata:
        return dict(status='not_loaded', checked_at=None, feed_count=0)
    status = 'partial' if metadata.get('coverage_partial') else 'loaded'
    if metadata.get('created_at') and timezone.localdate() > date.fromisoformat(metadata['created_at'][:10]) + timedelta(days=118):
        status = 'outdated'
    return dict(status=status,
                checked_at=metadata.get('created_at'), feed_count=len(metadata.get('feeds', [])),
                service_verification=metadata.get('service_verification', 'unknown'))

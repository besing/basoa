"""Download NAP archives and write a complete, resumable source manifest."""
import json
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from trails.transport.nap import NAPClient


class Command(BaseCommand):
    help = 'Discover NAP GTFS passenger feeds and cache downloads locally; never modifies trail data.'

    def add_arguments(self, parser):
        parser.add_argument('--directory', type=Path, default=Path('.local/transport/nap'))
        parser.add_argument('--dataset', action='append', type=int)

    def handle(self, *args, **options):
        directory = options['directory']
        directory.mkdir(parents=True, exist_ok=True)
        manifest_path = directory / 'manifest.json'
        previous = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
        previous = {x['id']: x for x in previous.get('feeds', [])}
        try:
            client = NAPClient()
            datasets = list(client.datasets())
        except ValueError as error:
            raise CommandError(str(error)) from error
        feeds, skipped, failed = [], [], []
        for dataset in datasets:
            if options['dataset'] and dataset['id'] not in options['dataset']:
                continue
            modes = dataset.get('tiposTransporte') or []
            if dataset.get('isObsolete') or (modes and all(x.get('id') == 4 for x in modes)):
                skipped.append({'id': dataset['id'], 'reason': 'obsolete or air-only'})
                continue
            resources = [x for x in dataset.get('ficheros', []) if x.get('nombreTipoFichero') == 'GTFS-ZIP']
            if not resources:
                skipped.append({'id': dataset['id'], 'reason': 'no supported GTFS schedule archive'})
                continue
            resource = max(resources, key=lambda x: x.get('fechaActualizacion', ''))
            identity = f"es-nap:{dataset['id']}"
            filename = f"dataset-{dataset['id']}.zip"
            target = directory / filename
            record = dict(id=identity, country_codes=['ES'], path=filename, name=dataset['nombre'],
                          dataset_id=dataset['id'], file_id=resource['id'],
                          publisher_updated_at=resource.get('fechaActualizacion'),
                          source_url=f"https://nap.transportes.gob.es/ConjuntoDato/Detail/{dataset['id']}",
                          attribution='NAP · Ministerio de Transportes y Movilidad Sostenible',
                          license_url='https://nap.transportes.gob.es/licencia-datos')
            try:
                old = previous.get(identity, {})
                if target.exists() and old.get('publisher_updated_at') == record['publisher_updated_at']:
                    import hashlib
                    sha = hashlib.sha256(target.read_bytes()).hexdigest()
                    if sha != old.get('sha256'):
                        sha = client.download(resource['id'], target)
                else:
                    sha = client.download(resource['id'], target)
                record.update(sha256=sha, fetched_at=timezone.now().isoformat())
                self.stdout.write(f"Downloaded/cached {identity}: {dataset['nombre']}")
            except ValueError as error:
                failed.append({'id': identity, 'reason': str(error)})
                if old and target.exists():
                    record = old
                else:
                    continue
            feeds.append(record)
            # Checkpoint after each feed. Incomplete manifests cannot be published as a full refresh.
            state = dict(version=1, complete=False, source='es-nap', feeds=feeds, failed=failed, skipped=skipped)
            manifest_path.write_text(json.dumps(state, ensure_ascii=False, indent=2))
        state = dict(version=1, complete=not failed, source='es-nap', feeds=feeds, failed=failed, skipped=skipped,
                     checked_at=timezone.now().isoformat(), targeted=bool(options['dataset']))
        manifest_path.write_text(json.dumps(state, ensure_ascii=False, indent=2))
        self.stdout.write(f"{len(feeds)} feeds, {len(skipped)} skipped, {len(failed)} failed. Manifest: {manifest_path}")
        if failed:
            raise CommandError('Some feeds failed; rerun to resume. Last-good archives were retained.')

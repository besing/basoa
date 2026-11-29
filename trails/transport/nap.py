"""NAP v2 adapter. Credentials are sent only to NAP, never to archive hosts."""
import hashlib
import json
import os
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, build_opener, HTTPRedirectHandler

ORIGIN = 'https://nap.transportes.gob.es'
MAX_DOWNLOAD = 500_000_000


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class NAPClient:
    def __init__(self, key=None):
        self.key = (key or os.environ.get('NAP_API_KEY', '')).strip().lower()
        if not self.key:
            raise ValueError('Set NAP_API_KEY in the local environment.')

    def get(self, path):
        if not path.startswith('/api/v2/'):
            raise ValueError('Unsupported NAP API path')
        for attempt in range(3):
            try:
                request = Request(ORIGIN + path, headers={'ApiKey': self.key, 'Accept': 'application/json'})
                with build_opener(NoRedirect()).open(request, timeout=45) as response:
                    result = json.load(response)
                if not result.get('success'):
                    raise ValueError('NAP reported an unsuccessful response.')
                return result.get('data')
            except HTTPError as error:
                if error.code in (401, 403):
                    raise ValueError('NAP authentication failed; verify NAP_API_KEY.') from None
                if error.code not in (429, 500, 502, 503, 504) or attempt == 2:
                    raise ValueError(f'NAP API request failed (HTTP {error.code}).') from None
            except (URLError, TimeoutError, OSError):
                if attempt == 2:
                    raise ValueError('NAP API unavailable after three attempts.') from None
            time.sleep(2 ** attempt)

    def datasets(self):
        # NAP paginates joined resource rows before grouping them into datasets.
        # A short page of datasets is therefore not an end-of-pagination signal.
        datasets = {}
        page = 1
        while page <= 1000:
            try:
                rows = self.get('/api/v2/conjunto-dato?' + urlencode({'page': page, 'items': 1000}))
            except ValueError as error:
                if page > 1 and 'HTTP 404' in str(error):
                    break
                raise
            if not isinstance(rows, list):
                raise ValueError('Unexpected NAP catalogue response.')
            if not rows:
                break
            changed = False
            for row in rows:
                existing = datasets.get(row['id'])
                if existing is None:
                    datasets[row['id']] = row
                    changed = True
                else:
                    resources = {f['id']: f for f in existing.get('ficheros', [])}
                    for resource in row.get('ficheros', []):
                        if resource['id'] not in resources:
                            resources[resource['id']] = resource
                            changed = True
                    existing['ficheros'] = list(resources.values())
            if not changed:
                raise ValueError('NAP pagination repeated a page; refusing incomplete discovery.')
            page += 1
        else:
            raise ValueError('NAP catalogue exceeded the pagination limit.')
        yield from datasets.values()

    def download(self, file_id, target):
        data = self.get(f'/api/v2/fichero/{int(file_id)}/descarga')
        url = data.get('enlaceDescarga', '') if isinstance(data, dict) else ''
        if urlparse(url).scheme != 'https' or not urlparse(url).hostname:
            raise ValueError('NAP returned an invalid archive download link.')
        target = Path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix('.part')
        try:
            # A separate request deliberately has no API key. Do not log signed URLs.
            with build_opener().open(Request(url), timeout=90) as response, temporary.open('wb') as output:
                size = 0
                while chunk := response.read(1024 * 1024):
                    size += len(chunk)
                    if size > MAX_DOWNLOAD:
                        raise ValueError('NAP archive exceeds the 500 MB download limit.')
                    output.write(chunk)
            import zipfile
            if not zipfile.is_zipfile(temporary):
                raise ValueError('NAP download is not a ZIP archive.')
            temporary.replace(target)
        except (HTTPError, URLError, TimeoutError, OSError):
            raise ValueError('Archive download failed; retry the manual fetch command.') from None
        finally:
            temporary.unlink(missing_ok=True)
        return hashlib.sha256(target.read_bytes()).hexdigest()

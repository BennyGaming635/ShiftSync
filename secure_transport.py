"""HTTP transport and revision handling for opaque SecureSync snapshots."""

from dataclasses import dataclass
import os
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request

from network_policy import open_https
from secure_vault import MAX_SNAPSHOT, material, open_snapshot, seal_snapshot

# Local development can point at a separate HTTPS deployment.
PRODUCTION_ENDPOINT = 'https://shiftsync-securesync.vercel.app'
UNCHANGED = object()


def endpoint():
    value = os.environ.get('SHIFTSYNC_SECURESYNC_ENDPOINT', PRODUCTION_ENDPOINT).rstrip('/')
    if not value:
        return ''
    url = urlsplit(value)
    if (url.scheme != 'https' or not url.hostname or url.username or url.password
            or url.query or url.fragment or url.path):
        return ''
    return value + '/api/vault'


class RevisionConflict(ValueError):
    pass


@dataclass(frozen=True)
class Snapshot:
    revision: str
    content: dict


class Vault:
    def __init__(self, destination, recovery_key):
        self.destination = destination
        self.key, self.access = material(recovery_key)

    def _request(self, method, **options):
        headers = {'Authorization': 'Bearer ' + self.access, 'User-Agent': 'ShiftSync SecureSync'}
        request = Request(self.destination, method=method, data=options.get('data'),
                          headers=headers | options.get('headers', {}))
        return open_https(request, lambda url: url == self.destination, timeout=12)

    def fetch(self, revision=None):
        try:
            condition = {'If-None-Match': revision} if revision else {}
            with self._request('GET', headers=condition) as response:
                revision = response.headers.get('ETag')
                if not revision:
                    raise ValueError('SecureSync did not return a snapshot revision.')
                return Snapshot(revision, open_snapshot(response.read(MAX_SNAPSHOT + 1), self.key))
        except HTTPError as error:
            if error.code == 304:
                return UNCHANGED
            if error.code == 404:
                return None
            raise ValueError(f'SecureSync could not download the vault (HTTP {error.code}).') from None
        except (URLError, TimeoutError):
            raise ValueError('SecureSync is offline. Your local data is still available.') from None

    def upload(self, payload, revision=None):
        condition = {'If-Match': revision} if revision else {'If-None-Match': '*'}
        try:
            with self._request('PUT', data=seal_snapshot(payload, self.key),
                               headers=condition | {'Content-Type': 'application/octet-stream'}) as response:
                updated = response.headers.get('ETag')
                if not updated:
                    raise ValueError('SecureSync did not return the new revision.')
                return updated
        except HTTPError as error:
            if error.code in (409, 412):
                raise RevisionConflict('The online copy changed. Review both versions before choosing what to keep.') from None
            raise ValueError(f'SecureSync could not upload the vault (HTTP {error.code}).') from None
        except (URLError, TimeoutError):
            raise ValueError('SecureSync is offline. Your local data is still available.') from None

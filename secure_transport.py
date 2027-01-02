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
    def __init__(self, destination, recovery_key, account=None):
        self.destination = destination
        self.account = account
        self.key, self.access = material(recovery_key)

    def _request(self, method, **options):
        headers = {'Authorization': 'Bearer ' + self.access, 'User-Agent': 'ShiftSync SecureSync'}
        if self.account:
            headers['X-ShiftSync-Account'] = self.account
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
            if error.code in (403, 428):
                raise AccountRequired('Upgrade SecureSync and sign in with your Clerk account.') from None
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
            if error.code in (403, 428):
                raise AccountRequired('Upgrade SecureSync and sign in with your Clerk account.') from None
            if error.code in (409, 412):
                raise RevisionConflict('The online copy changed. Review both versions before choosing what to keep.') from None
            raise ValueError(f'SecureSync could not upload the vault (HTTP {error.code}).') from None
        except (URLError, TimeoutError):
            raise ValueError('SecureSync is offline. Your local data is still available.') from None

class AccountRequired(ValueError):
    pass


def account_available(destination):
    import json

    if not destination:
        return {}
    health = destination.removesuffix('/api/vault') + '/api/health'
    try:
        with open_https(health, lambda url: url == health, timeout=8) as response:
            status = json.loads(response.read(65536))
            if not isinstance(status, dict) or not status.get('account'):
                return {}
            days = status.get('accountDaysRemaining')
            return {'available': True, 'deadline': status.get('accountDeadline'),
                    'days': days if type(days) is int and 0 <= days <= 7 else None,
                    'required': status.get('accountRequired') is True}
    except (OSError, ValueError, AttributeError):
        return {}


def sign_in_account(destination, access=None):
    """Authorize through Clerk in the browser, with a one-use loopback callback."""
    import base64
    import hashlib
    import hmac
    import json
    import secrets
    import time
    import webbrowser
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from urllib.parse import parse_qs, urlencode

    origin = destination.removesuffix('/api/vault')

    def read_json(url, form=None):
        request = Request(url, data=urlencode(form).encode('ascii') if form else None,
                          headers={'Accept': 'application/json'})
        with open_https(request, lambda next_url: next_url == url, timeout=15) as response:
            return json.loads(response.read(65536))

    account = read_json(origin + '/api/health').get('account')
    if not account:
        raise ValueError('Clerk sign-in is not enabled for this SecureSync service yet.')
    issuer = account['issuer']
    provider = urlsplit(issuer)
    if provider.scheme != 'https' or not provider.hostname or provider.username or provider.port:
        raise ValueError('The Clerk issuer is invalid.')
    metadata = read_json(issuer + '/.well-known/openid-configuration')
    authorize, token_url = metadata['authorization_endpoint'], metadata['token_endpoint']
    if metadata.get('issuer') != issuer or any(
        (urlsplit(url).scheme, urlsplit(url).netloc) != ('https', provider.netloc) for url in (authorize, token_url)
    ):
        raise ValueError('The Clerk sign-in URLs could not be verified.')

    redirect = 'http://127.0.0.1:53197/oauth'
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(32)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode('ascii')).digest()).decode('ascii').rstrip('=')
    authorization = authorize + '?' + urlencode({
        'client_id': account['clientId'], 'redirect_uri': redirect, 'response_type': 'code',
        'scope': 'openid profile', 'state': state, 'code_challenge': challenge, 'code_challenge_method': 'S256',
    })
    result = {}

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_GET(self):
            location = urlsplit(self.path)
            params = parse_qs(location.query)
            returned = params.get('state', [''])[0]
            valid = location.path == '/oauth' and hmac.compare_digest(returned, state)
            if valid:
                result['code'] = params.get('code', [''])[0]
            body = b'Sign-in received. Return to Shift Sync.' if valid else b'Invalid sign-in callback.'
            self.send_response(200 if valid else 400)
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Type', 'text/plain; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with HTTPServer(('127.0.0.1', 53197), Callback) as server:
        server.timeout = 0.5
        if not webbrowser.open(authorization):
            raise ValueError('Could not open the system browser for Clerk sign-in.')
        deadline = time.monotonic() + 180
        while 'code' not in result and time.monotonic() < deadline:
            server.handle_request()
    if not result.get('code'):
        raise ValueError('Clerk sign-in was cancelled or timed out.')
    token = read_json(token_url, {
        'grant_type': 'authorization_code', 'client_id': account['clientId'],
        'redirect_uri': redirect, 'code': result['code'], 'code_verifier': verifier,
    })['access_token']
    if access is not None:
        link = origin + '/api/vault-link'
        request = Request(link, method='POST', data=b'', headers={
            'Authorization': 'Bearer ' + token, 'X-ShiftSync-Vault-Credential': access,
        })
        try:
            with open_https(request, lambda url: url == link, timeout=15) as response:
                if response.status != 204:
                    raise ValueError('Clerk could not link the SecureSync vault.')
        except HTTPError as error:
            if error.code == 409:
                raise ValueError('This vault is linked to another account. Sign in to that account.') from None
            raise ValueError('Could not link the vault. Verify the recovery key and Clerk account.') from None
    return token

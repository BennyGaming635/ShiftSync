import hashlib
import json
import tempfile
import time
import re
from pathlib import Path
from shutil import rmtree
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request

from network_policy import https_url, open_https

from update_bundle import LIMIT, stage
from release_trust import MANIFEST, verify_release

VERSION = '1.6.0'
REPOSITORY = 'BennyGaming635/ShiftSync'
RELEASES = f'https://github.com/{REPOSITORY}/releases'
RELEASE_API = f'https://api.github.com/repos/{REPOSITORY}/releases'
API = RELEASE_API + '/latest'
CHANNELS = ('reg', 'beta')


def github_api_url(value):
    return https_url(value) and urlsplit(value).netloc == 'api.github.com'


def github_download_url(value):
    return https_url(value) and urlsplit(value).netloc in (
        'github.com', 'release-assets.githubusercontent.com', 'objects.githubusercontent.com')


def version_tuple(value):
    match = re.fullmatch(r'v?(\d{1,5})\.(\d{1,5})\.(\d{1,5})(?:-beta\.(\d{1,12}))?', value) if isinstance(value, str) else None
    if match is None:
        raise ValueError('The release uses an unsupported version number.')
    major, minor, patch, nightly = match.groups()
    return (int(major), int(minor), int(patch), nightly is None, int(nightly or 0))


def eligible_release(data, channel):
    if data.get('draft'):
        return False
    try:
        stable = version_tuple(data.get('tag_name'))[3]
    except ValueError:
        return False
    return bool(data.get('prerelease')) != stable and (stable or channel == 'beta')


def selected_release(data, current=None, channel='reg'):
    current = VERSION if current is None else current
    tag = data.get('tag_name', '')
    if not eligible_release(data, channel):
        raise ValueError('The release is unavailable on the selected channel.')
    version = version_tuple(tag)
    installed = version_tuple(current)
    returning = channel == 'reg' and not installed[3]
    available = returning or version > installed
    asset = next((item for item in data.get('assets', []) if item.get('name') == 'ShiftSync-Setup.exe'), {})
    download = RELEASES + '/download/' + tag + '/ShiftSync-Setup.exe'
    has_installer = asset.get('browser_download_url') == download
    patch_name = f'ShiftSync-Update-v{current}-to-{tag}.zip'
    patch_url = RELEASES + '/download/' + tag + '/' + patch_name
    patch = next((item for item in data.get('assets', [])
                  if item.get('name') == patch_name and item.get('browser_download_url') == patch_url
                  and type(item.get('size')) is int and 0 < item['size'] <= LIMIT
                  and re.fullmatch(r'sha256:[a-f0-9]{64}', item.get('digest') or '')), None)
    note = data.get('body')
    return {'version': tag, 'available': available, 'installer': download if has_installer else '',
            'patch': ({'url': patch_url, 'size': patch['size'], 'digest': patch['digest'][7:]} if available and patch and not returning else None),
            'returning': returning, 'release': RELEASES + '/tag/' + tag, 'notes': note[:8000] if isinstance(note, str) else ''}


def check_release(channel='reg'):
    headers = {'Accept': 'application/vnd.github+json', 'User-Agent': 'ShiftSync/' + VERSION}
    try:
        endpoint = RELEASE_API + '?per_page=30' if channel == 'beta' else API
        with open_https(Request(endpoint, headers=headers), github_api_url, timeout=12) as response:
            raw = response.read(1048577)
            if len(raw) > 1048576:
                raise ValueError('The release description is too large.')
        data = json.loads(raw)
        if channel == 'beta':
            candidates = [row for row in data if eligible_release(row, channel)]
            if not candidates:
                return {'message': 'No beta release has been published yet.'}
            data = max(candidates, key=lambda row: version_tuple(row['tag_name']))
        release = selected_release(data, channel=channel)
        if not release['available']:
            return release
        manifest_url = RELEASES + '/download/' + release['version'] + '/' + MANIFEST
        if not any(asset.get('browser_download_url') == manifest_url for asset in data.get('assets', [])):
            return {**release, 'patch': None, 'installer': '',
                    'message': 'This release has no trusted Shift Sync manifest.'}
        with open_https(Request(manifest_url, headers=headers), github_download_url, timeout=12) as response:
            manifest = response.read(65537)
        if len(manifest) > 65536:
            raise ValueError('The signed release manifest is too large.')
        assets = verify_release(manifest, release['version'])
        for key in ('patch', 'installer'):
            candidate = release[key]
            if not candidate:
                continue
            url = candidate['url'] if key == 'patch' else candidate
            name = url.rsplit('/', 1)[-1]
            metadata = assets.get(name)
            github_asset = next((item for item in data.get('assets', [])
                                 if item.get('browser_download_url') == url), {})
            if (not isinstance(metadata, dict) or metadata.get('size') != github_asset.get('size')
                    or 'sha256:' + str(metadata.get('digest')) != github_asset.get('digest')):
                release[key] = None if key == 'patch' else ''
        return release
    except HTTPError as error:
        if error.code == 403:
            raise ValueError('GitHub temporarily limited update checks. Try again later.') from None
        raise ValueError(f'GitHub could not check for updates (HTTP {error.code}).') from None
    except (URLError, TimeoutError):
        raise ValueError('Shift Sync could not reach GitHub. Try the update check again when online.') from None


def download_update(root, release, progress):
    patch = release['patch']
    folder = Path(tempfile.mkdtemp(prefix='update-', dir=root))
    archive = folder / 'update.zip'
    try:
        start = time.monotonic()
        received = 0
        digest = hashlib.sha256()
        request = Request(patch['url'], headers={'User-Agent': 'ShiftSync/' + VERSION})
        with open_https(request, github_download_url, timeout=25) as response, archive.open('xb') as destination:
            while chunk := response.read(256 * 1024):
                received += len(chunk)
                if received > patch['size']:
                    raise ValueError('The update is larger than GitHub reported.')
                destination.write(chunk)
                digest.update(chunk)
                elapsed = time.monotonic() - start
                eta = round((patch['size'] - received) * elapsed / received) if elapsed >= 1 else None
                progress(dict(phase='downloading', percent=received * 100 // patch['size'], eta=eta))
        if received != patch['size'] or digest.hexdigest() != patch['digest']:
            raise ValueError('The downloaded update did not pass verification.')
        progress(dict(phase='verifying', percent=100, eta=None))
        stage(archive, folder, VERSION, release['version'].lstrip('v'))
        archive.unlink()
        return folder
    except BaseException:
        rmtree(folder, ignore_errors=True)
        raise

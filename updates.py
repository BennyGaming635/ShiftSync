import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

VERSION = '1.3.0'
REPOSITORY = 'BennyGaming635/ShiftSync'
RELEASES = f'https://github.com/{REPOSITORY}/releases'
API = f'https://api.github.com/repos/{REPOSITORY}/releases/latest'


def version_tuple(value):
    if not isinstance(value, str) or not re.fullmatch(r'v?\d{1,5}(?:\.\d{1,5}){2}', value):
        raise ValueError('The release uses an unsupported version number.')
    return tuple(map(int, value.lstrip('v').split('.')))


def selected_release(data, current=VERSION):
    tag = data.get('tag_name', '')
    if data.get('draft') or data.get('prerelease'):
        raise ValueError('The latest release is not a complete Windows release.')
    version = version_tuple(tag)
    available = version > version_tuple(current)
    asset = next((item for item in data.get('assets', []) if item.get('name') == 'ShiftSync-Setup.exe'), {})
    download = RELEASES + '/download/' + tag + '/ShiftSync-Setup.exe'
    has_installer = asset.get('browser_download_url') == download
    note = data.get('body')
    return {'version': tag, 'available': available, 'installer': download if has_installer else '',
            'release': RELEASES + '/tag/' + tag, 'notes': note[:8000] if isinstance(note, str) else ''}


def check_release(token):
    headers = {'Accept': 'application/vnd.github+json', 'User-Agent': 'ShiftSync/' + VERSION}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    try:
        with urlopen(Request(API, headers=headers), timeout=12) as response:
            location = urlsplit(response.geturl())
            if location.scheme != 'https' or location.netloc != 'api.github.com':
                raise ValueError('The release service returned an unexpected address.')
            raw = response.read(512001)
            if len(raw) > 512000:
                raise ValueError('The release description is too large.')
        return selected_release(json.loads(raw))
    except HTTPError as error:
        if error.code in (401, 403, 404):
            raise ValueError('GitHub release access is needed. Add a read-only token for the private ShiftSync repo in Settings.') from None
        raise ValueError(f'GitHub could not check for updates (HTTP {error.code}).') from None
    except (URLError, TimeoutError):
        raise ValueError('Shift Sync could not reach GitHub. Try the update check again when online.') from None

import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

VERSION = '1.2.0'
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

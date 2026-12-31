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

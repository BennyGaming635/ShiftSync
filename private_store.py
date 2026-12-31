import json
from tempfile import NamedTemporaryFile

import win32crypt


# Use the current Windows user scope and suppress interactive DPAPI prompts.
NO_UI = 0x1


def write_private(path, value):
    content = json.dumps(value, ensure_ascii=False).encode('utf-8')
    protected = win32crypt.CryptProtectData(content, 'Shift Sync', None, None, None, NO_UI)
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, prefix='.shift-', delete=False) as stream:
            temporary = path.parent / stream.name
            stream.write(protected)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def read_private(path, default, legacy=None):
    if not path.exists():
        if legacy is None or not legacy.exists():
            return default
        write_private(path, json.loads(legacy.read_text('utf-8-sig')))
    _, content = win32crypt.CryptUnprotectData(path.read_bytes(), None, None, None, NO_UI)
    value = json.loads(content)
    if legacy is not None:
        legacy.unlink(missing_ok=True)
    return value

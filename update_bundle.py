"""Build and validate the Windows update bundle shipped beside the installer."""

import hashlib
import json
from pathlib import Path
import re
import shutil
from zipfile import ZIP_DEFLATED, ZipFile


def file_hash(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def inventory(root):
    return {path.relative_to(root).as_posix(): file_hash(path)
            for path in sorted(root.rglob('*')) if path.is_file()}


def build(base, target, old, new, output):
    before, after = inventory(base), inventory(target)
    if not all('ShiftSyncDesktop.exe' in items and 'engine/ShiftSyncEngine.exe' in items
               for items in (before, after)):
        raise ValueError('Use complete Windows installer payload directories.')
    changed = [name for name in sorted(before.keys() | after.keys())
               if before.get(name) != after.get(name)]
    if not changed or any(not safe_path(name) for name in changed):
        raise ValueError('The Windows payload has no changes or includes an unsupported update path.')
    manifest = {'base': old, 'version': new, 'files': [
        {'path': name, 'before': before.get(name), 'after': after.get(name)} for name in changed]}
    with ZipFile(output, 'w', ZIP_DEFLATED, compresslevel=6) as archive:
        archive.writestr('patch.json', json.dumps(manifest))
        for name in changed:
            if name in after:
                archive.write(target / name, 'files/' + name)


PART = re.compile(r'[A-Za-z0-9_.+@ -]+')
DEVICE = re.compile(r'(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)')
HASH = re.compile(r'[a-f0-9]{64}')
LIMIT = 512 * 1024 * 1024


def safe_path(name):
    return isinstance(name, str) and all(
        PART.fullmatch(part) and not part.endswith((' ', '.')) and not DEVICE.match(part)
        for part in name.split('/')) and not name.casefold().startswith(('unins', 'patch.json'))


def stage(bundle, folder, base, target):
    """Write only validated archive members into a fresh staging directory."""
    with ZipFile(bundle) as archive:
        entries = archive.infolist()
        names = {item.filename for item in entries}
        if len(entries) != len(names) or sum(item.file_size for item in entries) > LIMIT:
            raise ValueError('The update archive is too large or has duplicate files.')
        if 'patch.json' not in names or archive.getinfo('patch.json').file_size > 1024 * 1024:
            raise ValueError('The update manifest is missing or too large.')
        manifest = json.loads(archive.read('patch.json'))
        if manifest['base'] != base or manifest['version'] != target or not manifest['files']:
            raise ValueError('The update does not match this version of Shift Sync.')
        expected, seen = {'patch.json'}, set()
        for change in manifest['files']:
            name, before, after = (change[key] for key in ('path', 'before', 'after'))
            if (not safe_path(name) or name.casefold() in seen or before == after
                    or any(value is not None and not HASH.fullmatch(value) for value in (before, after))):
                raise ValueError('The update manifest contains an invalid file.')
            seen.add(name.casefold())
            if after:
                expected.add('files/' + name)
        if names != expected:
            raise ValueError('The update archive differs from its file list.')
        for name in expected - {'patch.json'}:
            output = folder / name
            output.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(name) as source, output.open('xb') as destination:
                shutil.copyfileobj(source, destination)
        for change in manifest['files']:
            if change['after'] and file_hash(folder / 'files' / change['path']) != change['after']:
                raise ValueError('The extracted update file did not pass verification.')
        (folder / 'patch.json').write_text(json.dumps(manifest), encoding='utf-8')


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base', type=Path)
    parser.add_argument('target', type=Path)
    parser.add_argument('old')
    parser.add_argument('new')
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    build(args.base, args.target, args.old, args.new, args.output)

"""Choose the next channel build and stamp the Windows payload version."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys


def git(*args):
    return subprocess.check_output(['git', *args], text=True).strip()


def emit(key, value):
    with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as stream:
        print(f'{key}={value}', file=stream)


def plan(channel, manual):
    if channel not in ('reg', 'beta'):
        raise ValueError('Unknown release channel')
    rows = json.loads(subprocess.check_output([
        'gh', 'api', f"repos/{os.environ['GITHUB_REPOSITORY']}/releases?per_page=50"
    ], text=True, encoding='utf-8'))
    stable = [row for row in rows if not row['draft'] and not row['prerelease']
              and re.fullmatch(r'v\d+\.\d+\.\d+', row['tag_name'])]
    stable.sort(key=lambda row: tuple(map(int, row['tag_name'][1:].split('.'))), reverse=True)
    regular = stable[0] if stable else None
    sha = git('rev-parse', f'origin/{channel}')
    base = regular['tag_name'] if regular else ''
    beta = [row for row in rows if not row['draft'] and row['prerelease']
            and re.fullmatch(r'v\d+\.\d+\.\d+-beta\.\d+', row['tag_name'])]
    if channel == 'beta' and beta:
        beta.sort(key=lambda row: tuple(map(int, re.findall(r'\d+', row['tag_name']))), reverse=True)
        base = beta[0]['tag_name']
    if channel == 'reg' and regular and not manual:
        old_commit = git('rev-list', '-n', '1', regular['tag_name'])
        if sha == old_commit:
            emit('run', 'false')
            return
    major, minor, patch = map(int, regular['tag_name'][1:].split('.')) if regular else (1, 5, 0)
    version = f'{major}.{minor}.{patch + 1}'
    if channel == 'beta':
        reg_source = git('show', 'origin/reg:updates.py')
        pinned = re.search(r"^VERSION = '(\d+)\.(\d+)\.(\d+)'$", reg_source, re.M)
        if pinned:
            reg_major, reg_minor, reg_patch = map(int, pinned.groups())
            major, minor, patch = max((major, minor, patch), (reg_major, reg_minor, reg_patch))
            version = f'{major}.{minor}.{patch + 1}'
        version += '-beta.' + datetime.now(timezone.utc).strftime('%Y%m%d%H%M')
    emit('run', 'true')
    emit('sha', sha)
    emit('version', version)
    emit('base', base.removeprefix('v'))


def stamp(version):
    if not re.fullmatch(r'\d+\.\d+\.\d+(?:-beta\.\d+)?', version):
        raise ValueError('Invalid build version')
    for filename, pattern, replacement in (
        ('updates.py', r"^VERSION = '[^']+'$", f"VERSION = '{version}'"),
        ('Installer.iss', r'^AppVersion=.+$', f'AppVersion={version}'),
    ):
        path = Path(filename)
        content, count = re.subn(pattern, replacement, path.read_text(encoding='utf-8'), flags=re.M)
        if count != 1:
            raise ValueError(f'Could not stamp {filename}')
        path.write_text(content, encoding='utf-8')


if __name__ == '__main__':
    if sys.argv[1] == 'plan':
        plan(sys.argv[2], sys.argv[3] == 'true')
    elif sys.argv[1] == 'stamp':
        stamp(sys.argv[2])
    else:
        raise SystemExit('Use plan or stamp')

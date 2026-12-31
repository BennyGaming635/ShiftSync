"""Sign scheduled release assets with the separately pinned automation key."""

import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from release_trust import AUTOMATION_PUBLIC_KEY, MANIFEST, decode, write_manifest

tag, directory = sys.argv[1:]
folder = Path(directory)
key = Ed25519PrivateKey.from_private_bytes(decode(os.environ.pop('SHIFT_SYNC_CI_SIGNING_KEY')))
if key.public_key().public_bytes_raw() != decode(AUTOMATION_PUBLIC_KEY):
    raise SystemExit('The automation key does not match the key pinned in Shift Sync.')
assets = [folder / 'ShiftSync-Setup.exe', *sorted(folder.glob('ShiftSync-Update-*.zip'))]
write_manifest(key, tag, folder / MANIFEST, assets)

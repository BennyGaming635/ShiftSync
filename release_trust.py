"""Verify release manifests and sign release assets with a local DPAPI-protected key."""

import argparse
import base64
import json
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from update_bundle import file_hash

PUBLIC_KEY = 'NgP7vMAHAU670RozhMr/2trnrfNBOyfW7X4GFKgCIP4='
AUTOMATION_PUBLIC_KEY = 'MtXuSwh5L/u4zVMNazFLh92nSVY9aJyndGlK2DD+ZPE='
MANIFEST = 'ShiftSync-Release.json'


def decode(value):
    return base64.b64decode(value, validate=True)


def verify_release(raw, tag):
    try:
        envelope = json.loads(raw)
        content = decode(envelope['payload'])
        signature = decode(envelope['signature'])
        try:
            Ed25519PublicKey.from_public_bytes(decode(PUBLIC_KEY)).verify(signature, content)
        except InvalidSignature:
            Ed25519PublicKey.from_public_bytes(decode(AUTOMATION_PUBLIC_KEY)).verify(signature, content)
        manifest = json.loads(content)
        if manifest['version'] != tag or not isinstance(manifest['assets'], dict):
            raise ValueError
        return manifest['assets']
    except (InvalidSignature, ValueError, TypeError, KeyError) as error:
        raise ValueError('This release could not be verified with the Shift Sync signing key.') from error


def write_manifest(key, version, output, files):
    assets = {file.name: {'size': file.stat().st_size, 'digest': file_hash(file)} for file in files}
    content = json.dumps({'version': version, 'assets': assets}, sort_keys=True).encode()
    envelope = {'payload': base64.b64encode(content).decode(),
                'signature': base64.b64encode(key.sign(content)).decode()}
    output.write_text(json.dumps(envelope), encoding='utf-8')


def main():
    from private_store import read_private, write_private

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('key', type=Path)
    parser.add_argument('--initialize', action='store_true')
    parser.add_argument('--version')
    parser.add_argument('--output', type=Path)
    parser.add_argument('assets', type=Path, nargs='*')
    args = parser.parse_intermixed_args()
    if args.initialize:
        if args.key.exists():
            parser.error('The signing key already exists.')
        args.key.parent.mkdir(parents=True, exist_ok=True)
        key = Ed25519PrivateKey.generate()
        write_private(args.key, base64.b64encode(key.private_bytes_raw()).decode())
        print(base64.b64encode(key.public_key().public_bytes_raw()).decode())
        return
    if not args.version or not args.output or not args.assets or not args.key.is_file():
        parser.error('Provide the existing signing key, version, output path, and all release assets.')
    key = Ed25519PrivateKey.from_private_bytes(decode(read_private(args.key, '')))
    if key.public_key().public_bytes_raw() != decode(PUBLIC_KEY):
        parser.error('The signing key does not match the key pinned in Shift Sync.')
    write_manifest(key, args.version, args.output, args.assets)

if __name__ == '__main__':
    main()

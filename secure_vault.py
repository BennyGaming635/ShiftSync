"""Key handling and an authenticated envelope for SecureSync vaults."""

import base64
import hashlib
import json
import re
import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

MAX_SNAPSHOT = 3 * 1024 * 1024
HEADER = b'ShiftSyncVault\x01'
KEY_FORMAT = re.compile(r'ss1_[A-Za-z0-9_-]{43}')


def new_recovery_key():
    return 'ss1_' + secrets.token_urlsafe(32)


def material(recovery_key):
    value = recovery_key.strip() if isinstance(recovery_key, str) else ''
    if not KEY_FORMAT.fullmatch(value):
        raise ValueError('Enter the complete SecureSync recovery key.')
    seed = base64.urlsafe_b64decode(value[4:] + '=')
    if base64.urlsafe_b64encode(seed).decode().rstrip('=') != value[4:]:
        raise ValueError('The SecureSync recovery key is invalid.')
    keys = HKDF(algorithm=hashes.SHA256(), length=64, salt=None,
                info=b'ShiftSync SecureSync recovery key v1').derive(seed)
    return keys[:32], base64.urlsafe_b64encode(keys[32:]).decode().rstrip('=')


def serialize(payload):
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()


def fingerprint(payload):
    return hashlib.sha256(serialize(payload)).hexdigest()


def seal_snapshot(payload, key):
    raw = serialize(payload)
    if len(raw) + len(HEADER) + 28 > MAX_SNAPSHOT:
        raise ValueError('This snapshot is too large for SecureSync. You can still save a local backup.')
    nonce = secrets.token_bytes(12)
    return HEADER + nonce + AESGCM(key).encrypt(nonce, raw, HEADER)


def open_snapshot(snapshot, key):
    if not snapshot.startswith(HEADER) or not len(HEADER) + 28 <= len(snapshot) <= MAX_SNAPSHOT:
        raise ValueError('The online snapshot has an unsupported format.')
    offset = len(HEADER)
    try:
        raw = AESGCM(key).decrypt(snapshot[offset:offset+12], snapshot[offset+12:], HEADER)
        payload = json.loads(raw)
    except (InvalidTag, UnicodeError, json.JSONDecodeError):
        raise ValueError('The recovery key could not unlock this SecureSync vault.') from None
    if not isinstance(payload, dict) or payload.get('format') != 1:
        raise ValueError('The online snapshot has an unsupported data format.')
    return payload

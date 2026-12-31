"""Portable, authenticated Shift Sync backup files."""

import json
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

MAGIC = b'ShiftSyncBackup\x01'
MAX_BYTES = 8 * 1024 * 1024


def derive(passphrase, salt):
    if not isinstance(passphrase, str) or not 12 <= len(passphrase) <= 1024:
        raise ValueError('Use a backup passphrase of at least 12 characters.')
    return Scrypt(salt=salt, length=32, n=2**17, r=8, p=1).derive(passphrase.encode())


def seal(payload, passphrase):
    content = json.dumps(payload, ensure_ascii=False).encode()
    if len(content) > MAX_BYTES - 128:
        raise ValueError('This backup exceeds the supported size.')
    salt, nonce = os.urandom(16), os.urandom(12)
    header = MAGIC + salt + nonce
    return header + AESGCM(derive(passphrase, salt)).encrypt(nonce, content, header)


def unseal(content, passphrase):
    start = len(MAGIC)
    if not content.startswith(MAGIC) or not start + 44 <= len(content) <= MAX_BYTES:
        raise ValueError('Choose a supported Shift Sync backup file.')
    salt, nonce = content[start:start+16], content[start+16:start+28]
    header = content[:start+28]
    try:
        raw = AESGCM(derive(passphrase, salt)).decrypt(nonce, content[len(header):], header)
        fields = json.loads(raw)
    except (InvalidTag, UnicodeError, json.JSONDecodeError):
        raise ValueError('The backup passphrase is incorrect or the file is damaged.') from None
    if not isinstance(fields, dict) or fields.get('format') != 1:
        raise ValueError('This backup format is unsupported.')
    return fields

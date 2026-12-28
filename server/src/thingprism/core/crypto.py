"""Envelope encryption for credentials stored in the database: API keys, proxy and mail passwords,
secrets of one-time codes.

Every value gets its own random 256-bit data key and is sealed with AES-GCM. The data key is
wrapped, also with AES-GCM, by a key-encryption key derived from ``THINGPRISM_SECRET_KEY`` with
HKDF-SHA256. Both layers authenticate a caller-chosen ``context`` (for example the row it belongs
to), so a sealed value cannot be copied to another row.

A sealed value records a fingerprint of the key that wrapped it. When the secret key changes, the
value is reported as unreadable (``SecretUnreadable``) and the user is asked to enter it again;
nothing is guessed or silently dropped.
"""

import base64
import hashlib
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

_VERSION = b"\x01"
_KEY_ID = 8
_NONCE = 12
_WRAPPED = 32 + 16  # data key + GCM tag
_HEADER = len(_VERSION) + _KEY_ID + _NONCE + _WRAPPED + _NONCE


class SecretUnreadable(Exception):
    """The value was sealed with another secret key, or is damaged."""


class SecretBox:
    def __init__(self, secret: bytes) -> None:
        kek = HKDF(
            algorithm=hashes.SHA256(), length=32, salt=b"thingprism", info=b"thingprism/kek/v1"
        ).derive(secret)
        self._kek = AESGCM(kek)
        self.key_id = hashlib.sha256(b"thingprism/key-id/" + kek).digest()[:_KEY_ID]

    def seal(self, plaintext: str, *, context: str) -> str:
        data_key = AESGCM.generate_key(bit_length=256)
        aad = _VERSION + self.key_id + context.encode()
        wrap_nonce, nonce = os.urandom(_NONCE), os.urandom(_NONCE)
        wrapped = self._kek.encrypt(wrap_nonce, data_key, aad)
        sealed = AESGCM(data_key).encrypt(nonce, plaintext.encode(), aad)
        token = _VERSION + self.key_id + wrap_nonce + wrapped + nonce + sealed
        return base64.urlsafe_b64encode(token).decode().rstrip("=")

    def open(self, token: str, *, context: str) -> str:
        try:
            raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
        except ValueError:
            raise SecretUnreadable("damaged value") from None
        if len(raw) <= _HEADER or raw[:1] != _VERSION:
            raise SecretUnreadable("damaged value")
        key_id = raw[1 : 1 + _KEY_ID]
        if key_id != self.key_id:
            raise SecretUnreadable("sealed with another secret key")
        offset = 1 + _KEY_ID
        wrap_nonce = raw[offset : offset + _NONCE]
        wrapped = raw[offset + _NONCE : offset + _NONCE + _WRAPPED]
        nonce = raw[offset + _NONCE + _WRAPPED : _HEADER]
        aad = _VERSION + key_id + context.encode()
        try:
            data_key = self._kek.decrypt(wrap_nonce, wrapped, aad)
            return AESGCM(data_key).decrypt(nonce, raw[_HEADER:], aad).decode()
        except (InvalidTag, UnicodeDecodeError):
            raise SecretUnreadable("damaged value or wrong context") from None


def key_hint(secret: str) -> str:
    """The last four characters, for recognising a key without revealing it."""
    return f"…{secret[-4:]}" if len(secret) >= 8 else "…"

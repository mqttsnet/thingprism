"""Messages between two programs that share a secret, over a connection others may listen to.

A server in somebody's own network is mostly reached without HTTPS. Its answers tell a computer what to
start, so the computer has to know that they come from that server and not from whoever has its address
today, and they hold passwords of proxies. AES-GCM does both: only who has the key can read or write.

``about`` says what a message is and is checked with it, so that none can be used in another place.
"""

import hashlib
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

NONCE = 12


class NotForUs(Exception):
    """Written with another key, changed on the way, or meant for another place."""


def key_from(secret: str, purpose: str) -> bytes:
    """A key of its own for every purpose. ``secret`` must be random: nothing here slows down guessing."""
    info = f"thingprism/{purpose}/v1".encode()
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=b"thingprism", info=info).derive(secret.encode())


def fingerprint(secret: str, purpose: str) -> str:
    """Names the secret to somebody who has it too, without telling it."""
    return hashlib.sha256(key_from(secret, purpose)).hexdigest()


def seal(key: bytes, message: bytes, *, about: str) -> bytes:
    nonce = os.urandom(NONCE)
    return nonce + AESGCM(key).encrypt(nonce, message, about.encode())


def unseal(key: bytes, sealed: bytes, *, about: str) -> bytes:
    try:
        return AESGCM(key).decrypt(sealed[:NONCE], sealed[NONCE:], about.encode())
    except (InvalidTag, ValueError):
        raise NotForUs(about) from None

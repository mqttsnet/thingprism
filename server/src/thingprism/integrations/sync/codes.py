"""The recovery code: what opens the box when no computer is left that has the key.

It is made by chance and long enough that nobody finds it by trying, so nothing has to slow down guessing.
A key pair is worked out from it. The computers keep only the public half, inside the box: they can give a
new key to the code after somebody was removed, without knowing it, and the server has nothing to forge
one for.
"""

import re
import secrets

from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

ALPHABET = "23456789ABCDEFGHJKMNPQRSTVWXYZ"
"""Without 0 and O, 1, I and L, and U: it is written down by hand and typed again."""
LENGTH, GROUP = 28, 4
"""137 bits."""


def new_code() -> str:
    code = "".join(secrets.choice(ALPHABET) for _ in range(LENGTH))
    return "-".join(code[i : i + GROUP] for i in range(0, LENGTH, GROUP))


def read_code(text: str) -> str | None:
    """As it was made, however it was typed. ``None``: it cannot be one."""
    code = re.sub(r"[\s\-–—]", "", text).upper()
    return code if len(code) == LENGTH and not set(code) - set(ALPHABET) else None


def private_of(code: str) -> bytes:
    """``code``: what ``read_code`` gave."""
    derive = HKDF(SHA256(), 32, salt=b"thingprism", info=b"thingprism/sync/1/recovery")
    return derive.derive(code.encode())


def public_of(code: str) -> bytes:
    return X25519PrivateKey.from_private_bytes(private_of(code)).public_key().public_bytes_raw()

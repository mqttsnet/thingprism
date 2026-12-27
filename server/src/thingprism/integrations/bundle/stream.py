"""A file of any size locked with a password: a backup on its way out of the installation.

It begins like an export of accounts (``integrations.bundle``), with other first bytes, and goes on with
pieces of one megabyte. Each is AES-256-GCM with the number of the piece as its nonce, and the last one is
marked in it, so pieces cannot be changed, moved, left out or cut off. The key belongs to this one file, so
no nonce is used twice.

What comes out of ``unlock`` is right piece by piece, but whole only once it has returned: write it to a file
that is thrown away when it raises.
"""

from collections.abc import Iterator
from typing import BinaryIO

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from thingprism.core.reasons import reason

from . import BundleError, create, head_size, open_head

SUFFIX = ".tpb"
MAGIC = b"\x89TPB\r\n\x1a\n"
PIECE = 1024 * 1024
_TAG = 16


def _nonce(number: int, last: bool) -> bytes:
    return number.to_bytes(11) + bytes([last])


def lock(source: BinaryIO, password: str) -> Iterator[bytes]:
    """The locked file, piece by piece."""
    keys = create(password, magic=MAGIC)
    cipher = AESGCM(keys.content)
    yield keys.header
    piece, number = source.read(PIECE), 0
    while True:
        following = source.read(PIECE)
        yield cipher.encrypt(_nonce(number, not following), piece, None)
        if not following:
            return
        piece, number = following, number + 1


def unlock(source: BinaryIO, out: BinaryIO, password: str) -> None:
    """Raises ``BundleError``, whose reason says what is wrong with the file or the password."""
    keys = open_head(source.read(head_size()), password, magic=MAGIC)
    cipher = AESGCM(keys.content)
    piece, number = source.read(PIECE + _TAG), 0
    while True:
        following = source.read(PIECE + _TAG)
        try:
            out.write(cipher.decrypt(_nonce(number, not following), piece, None))
        except (InvalidTag, ValueError):
            raise BundleError(reason("bundle_damaged")) from None
        if not following:
            return
        piece, number = following, number + 1

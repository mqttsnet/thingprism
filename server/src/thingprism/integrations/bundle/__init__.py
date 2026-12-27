"""The file accounts travel in from one computer to another: ``.tpx``, locked with a password.

::

    magic      8   89 "TPX" 0D 0A 1A 0A: shows a file that was changed as if it were text
    version    1   1
    memory     4   KiB; this and the next two are what Argon2id costs. All numbers are big-endian
    passes     4
    lanes      1
    salt      16   random
    checksum   8   the start of SHA-256 over everything above
    check     32   shows whether the password is right, before anything is opened
    content        a section: how many parts follow (2 bytes), then what the caller wrote
    parts          a section each: something sealed for this file by a computer, or nothing (length 0)

    a section  =  length (4), then so many bytes. The content is nonce (12) and AES-256-GCM with its tag;
                  a part is HPKE (RFC 9180, base mode) with X25519, HKDF-SHA256 and AES-256-GCM

Argon2id 1.3 turns the password into a master key, HKDF-SHA256 turns that, salted with SHA-256 of all
above ``checksum``, into ``check`` and the key of the content. So nothing in the header can be changed
without changing the keys, and the number of parts is authenticated. Only the header and the sizes can be
read without the password.

A part has a key pair of its own (``new_pair``). The private half is written into the content, and the
content is locked (``lock``), before there is anything to seal; then only the public half is left. The
computer that holds a sign-in seals it with that. So whoever puts the file together has nothing to open
the parts with, from before they leave their computer until somebody types the password again.

The file is untrusted. What it may cost to open is limited before any work is done, and every way it can
be wrong has its own reason: another kind of file, a newer version, a wrong password, a damaged file.
"""

import hashlib
import hmac
import os
import struct
import threading
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, field

from argon2.exceptions import HashingError
from argon2.low_level import Type, hash_secret_raw
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hpke
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from thingprism.core.reasons import reason, register_reasons
from thingprism.core.schemas import Reason
from thingprism.core.trace import register_hints

SUFFIX = ".tpx"
VERSION = 1
MAX_FILE = 24 * 1024 * 1024
MAX_SECTION = 16 * 1024 * 1024
MAX_PARTS = 500
PASSWORD_LEAST, PASSWORD_MOST = 8, 256

_MAGIC = b"\x89TPX\r\n\x1a\n"
_COST = struct.Struct(">IIB")
_SALT, _CHECKSUM, _CHECK = 16, 8, 32
_NAMED = len(_MAGIC) + 1 + _COST.size + _SALT
_HEADER = _NAMED + _CHECKSUM + _CHECK
_NONCE = 12
_LENGTH = struct.Struct(">I")
_COUNT = struct.Struct(">H")

register_reasons(
    {
        "bundle_not_ours": "这不是 ThingPrism 导出的文件",
        "bundle_newer": "这个文件是更新版本的 ThingPrism 导出的，请先更新这里的 ThingPrism",
        "bundle_password_wrong": "密码不对，请再试一次",
        "bundle_password_length": "密码要 {least} 到 {most} 位",
        "bundle_damaged": "这个文件不完整，或者被改动过，打不开",
        "bundle_too_large": "内容太多，一个文件最多 {limit} MB",
        "bundle_too_costly": "打开这个文件要占用太多内存，没有打开",
    }
)
register_hints(
    {
        "bundle_not_ours": ("选择以 .tpx 结尾的那个文件", None),
        "bundle_newer": ("更新以后再导入", "open_settings"),
        "bundle_damaged": ("重新传一次这个文件；还不行就在原来的电脑上再导出一次", None),
        "bundle_too_large": ("分几次导出，每次少选几个账号", None),
    }
)


class BundleError(Exception):
    """The file cannot be written or opened. ``reason`` says why."""

    def __init__(self, why: Reason) -> None:
        super().__init__(why.code)
        self.reason = why


@dataclass(frozen=True, slots=True)
class Cost:
    """What one try of a password costs. RFC 9106 asks for at least 64 MiB and three passes."""

    memory_kib: int = 128 * 1024
    passes: int = 3
    lanes: int = 4

    def refused(self) -> str | None:
        """The code of the reason not to do this for a file that somebody sent."""
        if self.lanes < 1 or self.passes < 1 or self.memory_kib < 8 * self.lanes:
            return "bundle_damaged"
        work = self.memory_kib * self.passes
        if self.memory_kib > 512 * 1024 or work > 2 * 1024 * 1024 or self.lanes > 16:
            return "bundle_too_costly"
        return None


@dataclass(frozen=True, slots=True)
class Keys:
    """The keys of one file. They are in memory only, for as long as the file is written or read."""

    named: bytes
    """The header up to the checksum."""
    _master: bytes = field(repr=False)

    def _derive(self, purpose: bytes) -> bytes:
        salt = hashlib.sha256(self.named).digest()
        return HKDF(SHA256(), 32, salt, b"thingprism/tpx/1/" + purpose).derive(self._master)

    @property
    def content(self) -> bytes:
        return self._derive(b"content")

    @property
    def header(self) -> bytes:
        checksum = hashlib.sha256(self.named).digest()[:_CHECKSUM]
        return self.named + checksum + self._derive(b"check")


@dataclass(frozen=True, slots=True)
class Bundle:
    content: bytes = field(repr=False)
    parts: list[bytes] = field(repr=False)
    """Still sealed. An empty one: what should have been there could not be taken along."""


_one_at_a_time = threading.Lock()
"""Many requests at once must not add up to more memory than one is allowed."""


def _keys(password: str, named: bytes, cost: Cost) -> Keys:
    # The same password typed on another system may arrive as other code points.
    secret = unicodedata.normalize("NFC", password).encode()
    try:
        with _one_at_a_time:
            master = hash_secret_raw(
                secret, named[-_SALT:], cost.passes, cost.memory_kib, cost.lanes, 32, Type.ID
            )
    except HashingError:
        raise BundleError(reason("bundle_too_costly")) from None
    return Keys(named, master)


_SUITE = hpke.Suite(hpke.KEM.X25519, hpke.KDF.HKDF_SHA256, hpke.AEAD.AES_256_GCM)
_INFO = b"thingprism/tpx/1/part"


def new_pair() -> tuple[bytes, bytes]:
    """A private key and the public key that belongs to it, 32 bytes each, for one part."""
    private = X25519PrivateKey.generate()
    return private.private_bytes_raw(), private.public_key().public_bytes_raw()


def seal(public: bytes, text: bytes) -> bytes:
    """What only the holder of the private key can read."""
    return _SUITE.encrypt(text, X25519PublicKey.from_public_bytes(public), _INFO)


def unseal(private: bytes, sealed: bytes) -> bytes:
    try:
        return _SUITE.decrypt(sealed, X25519PrivateKey.from_private_bytes(private), _INFO)
    except (InvalidTag, ValueError):
        raise BundleError(reason("bundle_damaged")) from None


def create(password: str, cost: Cost | None = None, *, magic: bytes = _MAGIC) -> Keys:
    """The keys of a new file. ``magic``: the eight bytes another kind of file begins with (``stream``)."""
    if not PASSWORD_LEAST <= len(password) <= PASSWORD_MOST:
        raise BundleError(reason("bundle_password_length", least=PASSWORD_LEAST, most=PASSWORD_MOST))
    cost = cost or Cost()
    numbers = _COST.pack(cost.memory_kib, cost.passes, cost.lanes)
    return _keys(password, magic + bytes([VERSION]) + numbers + os.urandom(_SALT), cost)


def lock(keys: Keys, content: bytes, parts: int = 0) -> bytes:
    """The file up to its parts. From here on nothing in it can be read without the password, and the
    ``parts`` that were announced can be put behind it with ``finish``."""
    if parts > MAX_PARTS:
        raise _too_large()
    nonce = os.urandom(_NONCE)
    section = nonce + AESGCM(keys.content).encrypt(nonce, _COUNT.pack(parts) + content, None)
    if len(section) > MAX_SECTION:
        raise _too_large()
    return keys.header + _LENGTH.pack(len(section)) + section


def finish(locked: bytes, parts: Sequence[bytes]) -> bytes:
    """The whole file. ``parts`` are sealed already; there have to be as many as were announced."""
    size = len(locked) + sum(_LENGTH.size + len(p) for p in parts)
    if size > MAX_FILE or any(len(p) > MAX_SECTION for p in parts):
        raise _too_large()
    return locked + b"".join(_LENGTH.pack(len(p)) + p for p in parts)


def write(keys: Keys, content: bytes) -> bytes:
    """A whole file without parts."""
    return finish(lock(keys, content), [])


def _too_large() -> BundleError:
    return BundleError(reason("bundle_too_large", limit=MAX_FILE // 1024 // 1024))


def read(data: bytes, password: str) -> Bundle:
    """Open a file that comes from anywhere."""
    if len(data) > MAX_FILE:
        raise _too_large()
    keys = open_head(data, password)
    sections: list[bytes] = []
    at = _HEADER
    while at < len(data):
        if len(data) - at < _LENGTH.size or len(sections) > MAX_PARTS:
            raise BundleError(reason("bundle_damaged"))
        (length,) = _LENGTH.unpack_from(data, at)
        at += _LENGTH.size
        if length > MAX_SECTION or length > len(data) - at:
            raise BundleError(reason("bundle_damaged"))
        sections.append(data[at : at + length])
        at += length
    if not sections:
        raise BundleError(reason("bundle_damaged"))
    try:
        content = AESGCM(keys.content).decrypt(sections[0][:_NONCE], sections[0][_NONCE:], None)
    except (InvalidTag, ValueError):
        raise BundleError(reason("bundle_damaged")) from None
    if len(content) < _COUNT.size or _COUNT.unpack_from(content) != (len(sections) - 1,):
        raise BundleError(reason("bundle_damaged"))
    return Bundle(content[_COUNT.size :], sections[1:])


def head_size() -> int:
    return _HEADER


def open_head(data: bytes, password: str, *, magic: bytes = _MAGIC) -> Keys:
    """The keys of a file that begins with ``data``, or what is wrong with it or with the password."""
    if data[: len(_MAGIC)] != magic:
        raise BundleError(reason("bundle_not_ours"))
    if len(data) > len(_MAGIC) and data[len(_MAGIC)] > VERSION:
        raise BundleError(reason("bundle_newer"))
    named, checksum = data[:_NAMED], data[_NAMED : _NAMED + _CHECKSUM]
    if (
        len(data) < _HEADER
        or data[len(_MAGIC)] != VERSION
        or hashlib.sha256(named).digest()[:_CHECKSUM] != checksum
    ):
        raise BundleError(reason("bundle_damaged"))
    cost = Cost(*_COST.unpack_from(named, len(_MAGIC) + 1))
    if (refused := cost.refused()) is not None:
        raise BundleError(reason(refused))
    if len(password) > PASSWORD_MOST:
        raise BundleError(reason("bundle_password_wrong"))
    keys = _keys(password, named, cost)
    if not hmac.compare_digest(keys.header, data[:_HEADER]):
        raise BundleError(reason("bundle_password_wrong"))
    return keys

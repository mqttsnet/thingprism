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
    parts          a section each

    a section  =  length (4), nonce (12), AES-256-GCM of the text with its tag (length counts both)

Argon2id 1.3 turns the password into a master key, HKDF-SHA256 turns that, salted with SHA-256 of all
above ``checksum``, into ``check`` and one key per section. So nothing in the header can be changed
without changing the keys, a section cannot stand in for another, and the number of parts is
authenticated. Only the header and the sizes can be read without the password.

A part is sealed with its own key by whoever has its content: a computer seals the sign-in it holds and
hands over only the result. Whoever puts the file together never sees it.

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
_NONCE, _TAG = 12, 16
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

    def part(self, number: int) -> bytes:
        """The key for the part with this number, from 1. ``seal`` and ``unseal`` take it."""
        if not 1 <= number <= MAX_PARTS:
            raise ValueError(f"no part {number}")
        return self._derive(b"part/%d" % number)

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
    """Still sealed, each with ``keys.part(number)``."""
    keys: Keys = field(repr=False)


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


def seal(key: bytes, text: bytes) -> bytes:
    """One section without its length. A key may seal more than once: the nonce is random."""
    nonce = os.urandom(_NONCE)
    return nonce + AESGCM(key).encrypt(nonce, text, None)


def unseal(key: bytes, sealed: bytes) -> bytes:
    if len(sealed) < _NONCE + _TAG:
        raise BundleError(reason("bundle_damaged"))
    try:
        return AESGCM(key).decrypt(sealed[:_NONCE], sealed[_NONCE:], None)
    except InvalidTag:
        raise BundleError(reason("bundle_damaged")) from None


def create(password: str, cost: Cost | None = None) -> Keys:
    """The keys of a new file."""
    if not PASSWORD_LEAST <= len(password) <= PASSWORD_MOST:
        raise BundleError(reason("bundle_password_length", least=PASSWORD_LEAST, most=PASSWORD_MOST))
    cost = cost or Cost()
    numbers = _COST.pack(cost.memory_kib, cost.passes, cost.lanes)
    return _keys(password, _MAGIC + bytes([VERSION]) + numbers + os.urandom(_SALT), cost)


def write(keys: Keys, content: bytes, parts: Sequence[bytes] = ()) -> bytes:
    """The whole file. ``parts`` are sealed already, in the order of their numbers."""
    if len(parts) > MAX_PARTS:
        raise BundleError(reason("bundle_too_large", limit=MAX_FILE // 1024 // 1024))
    sections = [seal(keys.content, _COUNT.pack(len(parts)) + content), *parts]
    size = _HEADER + sum(_LENGTH.size + len(s) for s in sections)
    if size > MAX_FILE or max(map(len, sections)) > MAX_SECTION:
        raise BundleError(reason("bundle_too_large", limit=MAX_FILE // 1024 // 1024))
    return keys.header + b"".join(_LENGTH.pack(len(s)) + s for s in sections)


def read(data: bytes, password: str) -> Bundle:
    """Open a file that comes from anywhere."""
    if len(data) > MAX_FILE:
        raise BundleError(reason("bundle_too_large", limit=MAX_FILE // 1024 // 1024))
    keys = _open(data, password)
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
    content = unseal(keys.content, sections[0])
    if len(content) < _COUNT.size or _COUNT.unpack_from(content) != (len(sections) - 1,):
        raise BundleError(reason("bundle_damaged"))
    return Bundle(content[_COUNT.size :], sections[1:], keys)


def _open(data: bytes, password: str) -> Keys:
    if data[: len(_MAGIC)] != _MAGIC:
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

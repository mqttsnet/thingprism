"""The box: the whole list, locked, as a server keeps it.

::

    magic      8   89 "TPS" 0D 0A 1A 0A
    version    1   1
    label          a length (4, big-endian) and so many bytes of JSON: which vault, which key, which number,
                   and that key once for every computer and once for the recovery code, each sealed for them
    nonce     12
    content        AES-256-GCM: a length (4), the book, and zeros up to a multiple of 16 KiB

The label can be read by the server, and is authenticated together with the content: nothing in it can be
changed without the box failing to open. The book in one piece means that the server cannot count what is
in it, see what changed, or leave something out; it can only give all of it or an earlier one.

**The key** is 32 random bytes, sealed for each computer with HPKE (RFC 9180, base mode: X25519,
HKDF-SHA256, AES-256-GCM). HPKE does not say who sealed, so a key that takes the place of another, after a
computer was removed, comes with a proof: an HMAC over the new key, made with the one before. Whoever has
the old key can check it, and the server, which never had one, cannot make it.
"""

import base64
import hmac
import json
import os
import struct
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hpke
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from pydantic import BaseModel, Field, ValidationError

VERSION = 1
MAX_BOX = 4 * 1024 * 1024
MAX_LABEL = 64 * 1024
MAX_COMPUTERS = 10
PROOFS = 100
"""How many removals a computer may have missed. After more than that it needs a new link."""
STEP = 16 * 1024
"""The size of a box says how many accounts there are, but not more exactly than this."""

_MAGIC = b"\x89TPS\r\n\x1a\n"
_LENGTH = struct.Struct(">I")
_NONCE = 12
_TAG = 16
_SUITE = hpke.Suite(hpke.KEM.X25519, hpke.KDF.HKDF_SHA256, hpke.AEAD.AES_256_GCM)
_RECOVERY = b"recovery"


class BoxRefused(Exception):
    """``damaged``: not a box, or changed, or not with this key. ``newer``: of a later version.
    ``not_for_us``: the key was not given to us. ``unproven``: a new key without the proof.
    ``too_large``: more than a server takes."""

    def __init__(self, why: Literal["damaged", "newer", "not_for_us", "unproven", "too_large"]) -> None:
        super().__init__(why)
        self.why = why


@dataclass(frozen=True, slots=True)
class Key:
    """The key of a vault. ``epoch`` counts them: one more after every removal."""

    epoch: int
    secret: bytes = field(repr=False)

    @classmethod
    def new(cls, epoch: int = 1) -> "Key":
        return cls(epoch, os.urandom(32))

    def _derive(self, purpose: bytes) -> bytes:
        info = b"thingprism/sync/1/" + purpose
        return HKDF(SHA256(), 32, salt=b"thingprism", info=info).derive(self.secret)

    @property
    def content(self) -> bytes:
        return self._derive(b"content")

    @property
    def successor(self) -> bytes:
        """Proves later keys. It is kept in the book, so that every computer can prove the next one to those
        that are still at this one. It opens nothing."""
        return self._derive(b"successor")

    @property
    def name(self) -> bytes:
        return self._derive(b"name")


class _Written(BaseModel):
    vault: uuid.UUID
    epoch: int = Field(ge=1, le=2**31)
    number: int = Field(ge=1, le=2**53)
    given: dict[uuid.UUID, str] = Field(max_length=MAX_COMPUTERS)
    recovery: str = Field(max_length=200)
    proofs: dict[int, str] = Field(max_length=PROOFS)


@dataclass(frozen=True, slots=True)
class Label:
    """What a box says about itself. Believed only once the box has opened."""

    vault: uuid.UUID
    epoch: int
    number: int
    given: Mapping[uuid.UUID, bytes]
    recovery: bytes
    proofs: Mapping[int, bytes]
    _head: bytes = field(repr=False)
    _rest: bytes = field(repr=False)


def new_pair() -> tuple[bytes, bytes]:
    """The private key of a computer and the public one that belongs to it."""
    private = X25519PrivateKey.generate()
    return private.private_bytes_raw(), private.public_key().public_bytes_raw()


def pack(
    content: bytes,
    *,
    vault: uuid.UUID,
    number: int,
    key: Key,
    computers: Mapping[uuid.UUID, bytes],
    recovery: bytes,
    earlier: Mapping[int, bytes],
) -> bytes:
    """``computers`` and ``recovery``: the public keys of all who shall be able to open it.
    ``earlier``: ``Key.successor`` of the keys before this one, by epoch."""
    proofs = {
        epoch: _b64(_proof(successor, vault, key)) for epoch, successor in sorted(earlier.items())[-PROOFS:]
    }
    written = {
        "vault": str(vault),
        "epoch": key.epoch,
        "number": number,
        "given": {str(c): _b64(_give(key, public, vault, c.bytes)) for c, public in computers.items()},
        "recovery": _b64(_give(key, recovery, vault, _RECOVERY)),
        "proofs": proofs,
    }
    label = json.dumps(written, separators=(",", ":")).encode()
    head = _MAGIC + bytes([VERSION]) + _LENGTH.pack(len(label)) + label
    plain = _LENGTH.pack(len(content)) + content
    plain += bytes(-len(plain) % STEP)
    nonce = os.urandom(_NONCE)
    box = head + nonce + AESGCM(key.content).encrypt(nonce, plain, head)
    if len(box) > MAX_BOX or len(label) > MAX_LABEL or len(computers) > MAX_COMPUTERS:
        raise BoxRefused("too_large")
    return box


def read_label(box: bytes) -> Label:
    """What is written on it, for finding the key. The box may come from anywhere."""
    start = len(_MAGIC) + 1 + _LENGTH.size
    if len(box) > MAX_BOX or len(box) < start or box[: len(_MAGIC)] != _MAGIC:
        raise BoxRefused("damaged")
    if box[len(_MAGIC)] > VERSION:
        raise BoxRefused("newer")
    (length,) = _LENGTH.unpack_from(box, len(_MAGIC) + 1)
    if length > MAX_LABEL or len(box) < start + length + _NONCE + _TAG:
        raise BoxRefused("damaged")
    try:
        written = _Written.model_validate_json(box[start : start + length])
        return Label(
            written.vault,
            written.epoch,
            written.number,
            {computer: _raw(sealed) for computer, sealed in written.given.items()},
            _raw(written.recovery),
            {epoch: _raw(proof) for epoch, proof in written.proofs.items()},
            box[: start + length],
            box[start + length :],
        )
    except (ValidationError, ValueError):
        raise BoxRefused("damaged") from None


def open_box(label: Label, key: Key) -> bytes:
    if label.epoch != key.epoch:
        raise BoxRefused("damaged")
    try:
        plain = AESGCM(key.content).decrypt(label._rest[:_NONCE], label._rest[_NONCE:], label._head)
        (length,) = _LENGTH.unpack_from(plain)
    except (InvalidTag, ValueError, struct.error):
        raise BoxRefused("damaged") from None
    if length > len(plain) - _LENGTH.size:
        raise BoxRefused("damaged")
    return plain[_LENGTH.size : _LENGTH.size + length]


def key_for(label: Label, computer: uuid.UUID, private: bytes, known: Key | None) -> Key:
    """The key of this box for a computer. ``known``: the last one it had. A later one counts only with its
    proof; an earlier one never comes back, because a computer that was removed may have it."""
    if known is not None and label.epoch == known.epoch:
        return known
    if known is not None and label.epoch < known.epoch:
        raise BoxRefused("unproven")
    if computer not in label.given:
        raise BoxRefused("not_for_us")
    found = _take(label, label.given[computer], private, computer.bytes)
    if known is not None and not _is_proven(label, known, found):
        raise BoxRefused("unproven")
    return found


def key_for_code(label: Label, private: bytes) -> Key:
    """The same for the recovery code."""
    return _take(label, label.recovery, private, _RECOVERY)


def _is_proven(label: Label, known: Key, new: Key) -> bool:
    proof = label.proofs.get(known.epoch)
    return proof is not None and hmac.compare_digest(proof, _proof(known.successor, label.vault, new))


def _proof(successor: bytes, vault: uuid.UUID, new: Key) -> bytes:
    said = b"thingprism/sync/1/proof" + vault.bytes + _LENGTH.pack(new.epoch) + new.name
    return hmac.digest(successor, said, "sha256")


def _info(vault: uuid.UUID, epoch: int, whom: bytes) -> bytes:
    return b"thingprism/sync/1/key" + vault.bytes + _LENGTH.pack(epoch) + whom


def _give(key: Key, public: bytes, vault: uuid.UUID, whom: bytes) -> bytes:
    return _SUITE.encrypt(
        key.secret, X25519PublicKey.from_public_bytes(public), _info(vault, key.epoch, whom)
    )


def _take(label: Label, sealed: bytes, private: bytes, whom: bytes) -> Key:
    try:
        ours = X25519PrivateKey.from_private_bytes(private)
        secret = _SUITE.decrypt(sealed, ours, _info(label.vault, label.epoch, whom))
    except (InvalidTag, ValueError):
        raise BoxRefused("not_for_us") from None
    if len(secret) != 32:
        raise BoxRefused("damaged")
    return Key(label.epoch, secret)


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode()


def _raw(text: str) -> bytes:
    return base64.b64decode(text, validate=True)

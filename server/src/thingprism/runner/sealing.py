"""From one computer to another through a server that shall not read it.

::

    target.offer(number)              -> a public key, made for this one transfer
    seal(public_key, data, about)     -> bytes for the target only
    target.open(number, sealed, about)

The computer that is to receive something makes a key pair for this one time and keeps the private half in
memory for some minutes. The other one seals for the public half. The server passes both on and can open
nothing, now or later: with the private key gone, neither can anybody else.

It protects what is passed on from being read, stored or logged on the way. It does not protect from a
server that deceives: that could hand out a key of its own. Between paired computers, which know each
other's keys, the public key is checked as well.
"""

import os
import threading
import time
import uuid
from dataclasses import dataclass, field

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

GOOD_FOR_SECONDS = 900.0
VERSION = b"\x01"
KEY, NONCE = 32, 12


class NotForUs(Exception):
    """It was sealed for somebody else or for another purpose, was changed, or came too late."""


@dataclass(slots=True)
class _Offer:
    private: X25519PrivateKey = field(repr=False)
    until: float


class Offers:
    """The transfers this computer waits for. Every key opens once."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._offers: dict[uuid.UUID, _Offer] = {}

    def offer(self, number: uuid.UUID) -> bytes:
        """The public key for one transfer. Asked again, there is a new one, and the old one opens nothing."""
        private = X25519PrivateKey.generate()
        now = time.monotonic()
        with self._lock:
            self._offers = {n: o for n, o in self._offers.items() if o.until > now}
            self._offers[number] = _Offer(private, now + GOOD_FOR_SECONDS)
        return _raw(private.public_key())

    def open(self, number: uuid.UUID, sealed: bytes, about: str) -> bytes:
        with self._lock:
            offer = self._offers.pop(number, None)
        if offer is None or offer.until < time.monotonic():
            raise NotForUs
        if len(sealed) < 1 + KEY + NONCE or sealed[:1] != VERSION:
            raise NotForUs
        theirs, rest = sealed[1 : 1 + KEY], sealed[1 + KEY :]
        try:
            shared = offer.private.exchange(X25519PublicKey.from_public_bytes(theirs))
            key = _key(shared, theirs, _raw(offer.private.public_key()), about)
            return ChaCha20Poly1305(key).decrypt(rest[:NONCE], rest[NONCE:], VERSION + about.encode())
        except (InvalidTag, ValueError) as exc:
            raise NotForUs from exc

    def forget(self, number: uuid.UUID) -> None:
        with self._lock:
            self._offers.pop(number, None)


def seal(public_key: bytes, data: bytes, about: str) -> bytes:
    """``about`` says what it is and for what (``conversation:codex:<id>``): opened under another heading it
    does not open at all."""
    ours = X25519PrivateKey.generate()
    try:
        shared = ours.exchange(X25519PublicKey.from_public_bytes(public_key))
    except ValueError as exc:
        raise NotForUs from exc
    mine = _raw(ours.public_key())
    nonce = os.urandom(NONCE)
    key = _key(shared, mine, public_key, about)
    return VERSION + mine + nonce + ChaCha20Poly1305(key).encrypt(nonce, data, VERSION + about.encode())


def _raw(key: X25519PublicKey) -> bytes:
    return key.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def _key(shared: bytes, sender: bytes, receiver: bytes, about: str) -> bytes:
    info = b"thingprism transfer 1\x00" + sender + receiver + about.encode()
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=info).derive(shared)

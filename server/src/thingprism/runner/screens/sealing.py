"""What goes between a screen and the server when others may listen to the way (``core/channel.py``).

Every message is sealed for its place: this connection, this direction, and the how-manieth it is. So
nobody can read one, write one, leave one out, or send an old one again.
"""

import base64
import uuid
from typing import Literal

from thingprism.core import channel
from thingprism.core.channel import NotForUs as NotForUs

PROOF = "X-ThingPrism-Proof"
ADDED = 28
"""How much longer a sealed message is."""
Side = Literal["computer", "server"]


def _about(number: uuid.UUID, what: str) -> str:
    return f"screen:{number}:{what}"


def prove(key: bytes, number: uuid.UUID) -> str:
    """Says who connects without telling the secret. Good for this one connection."""
    return base64.b64encode(channel.seal(key, b"", about=_about(number, "proof"))).decode()


def proven(key: bytes, number: uuid.UUID, proof: str) -> bool:
    try:
        return channel.unseal(key, base64.b64decode(proof), about=_about(number, "proof")) == b""
    except (NotForUs, ValueError):
        return False


class Messages:
    """One side of a connection. Without ``key`` the way is safe by itself (HTTPS), and nothing is changed."""

    def __init__(self, key: bytes | None, number: uuid.UUID, side: Side) -> None:
        self._key, self._number = key, number
        self._here, self._there = side, "server" if side == "computer" else "computer"
        self._sent = self._heard = 0

    def seal(self, message: bytes) -> bytes:
        if self._key is None:
            return message
        self._sent += 1
        return channel.seal(self._key, message, about=_about(self._number, f"{self._here}:{self._sent}"))

    def open(self, message: bytes) -> bytes:
        """Raises ``NotForUs``: the connection must not be used any more."""
        if self._key is None:
            return message
        self._heard += 1
        about = _about(self._number, f"{self._there}:{self._heard}")
        return channel.unseal(self._key, message, about=about)

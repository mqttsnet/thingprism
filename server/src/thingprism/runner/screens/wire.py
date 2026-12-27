"""What a screen process and its viewers say to each other over a port on this computer.

The viewer starts with one line of JSON, ``Greeting``; whoever does not know the token is cut off. Then
both send frames: one letter, the length in four bytes, and the content.
"""

import asyncio
import struct
from typing import Literal

from pydantic import BaseModel, Field

HEAD = struct.Struct(">cI")
LONGEST = 1 << 20
"""No frame is longer: a wrong length must not make us wait for a gigabyte."""

OUTPUT = b"o"
"""To the viewer: bytes for the terminal."""
CLEAR = b"c"
"""To the viewer: start with an empty terminal. What comes next is everything there is to see."""
ENDED = b"e"
"""To the viewer: the program is over."""
SIZE = b"s"
"""Both ways: ``{"cols", "rows"}``."""
INPUT = b"i"
"""From the viewer: bytes as a terminal makes them of what is typed."""
PASTE = b"p"
"""From the viewer: text, to go in as pasted."""
KEY = b"k"
"""From the viewer: the name of a key, see ``keys``."""


class Greeting(BaseModel):
    token: str = Field(max_length=200)
    watch: bool = True
    """False: only to type or to change the size, without the output."""


class Size(BaseModel):
    cols: int = Field(ge=20, le=500)
    rows: int = Field(ge=5, le=300)


Frame = tuple[bytes, bytes]
Side = Literal["process", "viewer"]


def pack(kind: bytes, content: bytes = b"") -> bytes:
    return HEAD.pack(kind, len(content)) + content


async def read(reader: asyncio.StreamReader) -> Frame | None:
    """The next frame; None when the other side is gone or talks nonsense."""
    try:
        kind, length = HEAD.unpack(await reader.readexactly(HEAD.size))
        if length > LONGEST:
            return None
        return kind, await reader.readexactly(length)
    except (asyncio.IncompleteReadError, ConnectionError, OSError):
        return None

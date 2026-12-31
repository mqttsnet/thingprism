"""Reading what an application sends: only so much, in good time, and only what can be passed on.

A key is all it takes to send something here, and one process answers everybody. A request that is enormous,
never ends, or is built to be hard to read must cost the others nothing.
"""

import asyncio
import json
import re
from typing import Any, NoReturn

from fastapi import Request

from thingprism.integrations.llm import Part, read_form

MAX_BODY = 64 * 1024 * 1024
"""Conversations with pictures are large."""
QUIET_SECONDS = 30.0
"""How long to wait for the next piece."""
MOST_VALUES = 1_000_000
"""Reading JSON keeps everybody waiting. How long depends less on its size, which is mostly text and
pictures, than on how many values it has."""

_HALF_PAIR = re.compile(r"\\u[dD][89a-fA-F]")


async def read_json(request: Request, most: int = MAX_BODY) -> Any:
    """``None`` when it is no JSON that can be used."""
    raw = await _read(request, most)
    return parse(raw) if raw is not None else None


async def read_a_form(request: Request, most: int = MAX_BODY) -> list[Part] | None:
    """``None`` when it is no form that can be used."""
    raw = await _read(request, most)
    return read_form(raw, request.headers.get("content-type") or "") if raw is not None else None


async def _read(request: Request, most: int) -> bytes | None:
    data, pieces = bytearray(), request.stream()
    try:
        while True:
            async with asyncio.timeout(QUIET_SECONDS):
                piece = await anext(pieces, None)
            if piece is None:
                return bytes(data)
            data += piece
            if len(data) > most:
                return None
    except TimeoutError:
        return None


def parse(raw: bytes) -> Any:
    if raw.count(b",") > MOST_VALUES:
        return None
    try:
        text = raw.decode("utf-8-sig")
        value = json.loads(text, parse_constant=_no_number)
        if _HALF_PAIR.search(text):  # half a character cannot be sent on, and is found only by trying
            json.dumps(value, ensure_ascii=False).encode()
    except (ValueError, RecursionError):
        return None
    return value


def _no_number(name: str) -> NoReturn:
    """Python reads ``NaN`` and ``Infinity``, which are no JSON."""
    raise ValueError(name)

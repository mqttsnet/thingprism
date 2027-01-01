"""Small helpers shared by the translators: reading loose JSON, and names and ids."""

import json
import re
import uuid
from collections.abc import Iterable
from typing import Any, Literal

from .conversation import EFFORTS, Document, Effort, Image

Protocol = Literal["chat", "responses", "messages", "generate"]
PROTOCOLS: tuple[Protocol, ...] = ("chat", "responses", "messages", "generate")

_DATA_URL = re.compile(r"^data:([\w.+-]+/[\w.+-]+)?(?:;[\w=.+-]+)*;base64,(.*)$", re.DOTALL)
_UNSAFE = re.compile(r"[^A-Za-z0-9_-]")
MAX_TOOL_NAME = 64
"""The shortest limit among the services."""


def text(value: Any) -> str:
    return value if isinstance(value, str) else ""


def items(value: Any) -> list[dict[str, Any]]:
    """The objects in a list; anything else is left out."""
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def number(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def decimal(value: Any) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def flag(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


def effort(value: Any) -> Effort | None:
    return next((known for known in EFFORTS if known == value), None)


def arguments(raw: str) -> dict[str, Any]:
    """A tool call's arguments as an object, for services that want one."""
    try:
        value = json.loads(raw or "{}")
    except ValueError:
        value = raw
    return value if isinstance(value, dict) else {"input": value}


def image(address: str) -> Image:
    """An image from an address, which may hold the data itself (``data:image/png;base64,…``)."""
    if match := _DATA_URL.match(address):
        return Image(match[1] or "image/png", match[2])
    return Image(url=address)


def image_address(value: Image) -> str:
    return value.url or f"data:{value.media_type};base64,{value.data}"


def document(address: str, name: str) -> Document:
    if match := _DATA_URL.match(address):
        return Document(match[1] or "application/pdf", match[2], name=name)
    return Document(url=address, name=name)


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex}"


def tool_name(wanted: str, taken: Iterable[str]) -> str:
    """A name every service accepts, not used by another tool of the request."""
    base = _UNSAFE.sub("_", wanted)[:MAX_TOOL_NAME] or "tool"
    used, name, count = set(taken), base, 2
    while name in used:
        ending = f"_{count}"
        name, count = base[: MAX_TOOL_NAME - len(ending)] + ending, count + 1
    return name


# ------------------------------------------------------------------ seals of reasoning

_SEAL = "tp-seal:"
"""Marks a signature that travels through a client of another protocol."""


def seal(signature: str, origin: str, client: Protocol) -> str:
    """How a client sees a signature: as it is in its own protocol, else marked with its origin."""
    return signature if origin == client or not signature else f"{_SEAL}{origin}:{signature}"


def unseal(signature: str, client: Protocol) -> tuple[str, str]:
    """The signature and its origin, when the client sends it back."""
    if not signature.startswith(_SEAL):
        return signature, client
    origin, _, original = signature.removeprefix(_SEAL).partition(":")
    return original, origin


def is_sealed(signature: str) -> bool:
    return signature.startswith(_SEAL)

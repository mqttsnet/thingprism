"""Server-sent events: the framing all three protocols stream in."""

import json
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

MAX_EVENT = 32 * 1024 * 1024
"""An event longer than this is not from a model."""


@dataclass(frozen=True, slots=True)
class ServerEvent:
    name: str
    data: str

    def json(self) -> dict[str, Any] | None:
        """The data as an object; ``None`` when it is something else, such as ``[DONE]``."""
        try:
            value = json.loads(self.data)
        except (ValueError, RecursionError):
            return None
        return value if isinstance(value, dict) else None

    def encode(self) -> bytes:
        lines = [f"event: {self.name}"] if self.name else []
        lines += [f"data: {line}" for line in self.data.split("\n")]
        return ("\n".join(lines) + "\n\n").encode()


def event(data: dict[str, Any], name: str = "") -> bytes:
    return ServerEvent(name, dumps(data)).encode()


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


class Decoder:
    """Turns bytes, cut anywhere, into events."""

    def __init__(self) -> None:
        self._buffer = bytearray()
        self._name = ""
        self._data: list[str] = []
        self._size = 0

    def feed(self, chunk: bytes) -> Iterator[ServerEvent]:
        ended = b"\n" in chunk or b"\r" in chunk or self._buffer.endswith(b"\r")
        self._buffer += chunk
        if len(self._buffer) + self._size > MAX_EVENT:
            raise ValueError("event too long")
        if not ended:  # one long line in many pieces: looking through all of it each time would take ages
            return
        # A chunk may end between \r and \n: that \r waits for the next one.
        end = len(self._buffer) - self._buffer.endswith(b"\r")
        *lines, rest = self._buffer[:end].replace(b"\r\n", b"\n").replace(b"\r", b"\n").split(b"\n")
        self._buffer = bytearray(rest + self._buffer[end:])
        for line in lines:
            if (found := self._line(line.decode("utf-8", "replace"))) is not None:
                yield found

    def finish(self) -> Iterator[ServerEvent]:
        """What a stream that ends without an empty line still held."""
        rest, self._buffer = bytes(self._buffer), bytearray()
        for line in (rest.rstrip(b"\r"), b""):
            if (found := self._line(line.decode("utf-8", "replace"))) is not None:
                yield found

    def _line(self, line: str) -> ServerEvent | None:
        if not line:
            name, data = self._name, self._data
            self._name, self._data, self._size = "", [], 0
            return ServerEvent(name, "\n".join(data)) if data else None
        field, _, value = line.partition(":")
        value = value.removeprefix(" ")
        if field == "event":
            self._name = value
        elif field == "data":
            self._data.append(value)
            self._size += len(value)
        return None

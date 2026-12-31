"""What a translator of one protocol has to be able to do."""

import typing
from collections.abc import Iterator
from typing import Any

from .conversation import Event, Reply, Request
from .shapes import Protocol
from .sse import ServerEvent


class StreamBroken(Exception):
    """The service reported an error inside a stream, or the stream ended in the middle. ``error`` is
    its error object; what it means is the vendor's business."""

    def __init__(self, error: dict[str, Any]) -> None:
        super().__init__("the stream broke")
        self.error = error


class StreamReader(typing.Protocol):
    """Follows a service's stream."""

    def feed(self, event: ServerEvent) -> Iterator[Event]:
        """Raises ``StreamBroken``."""
        ...

    def finish(self) -> Iterator[Event]:
        """The stream has ended. Raises ``StreamBroken`` when the answer was not complete."""
        ...


class StreamWriter(typing.Protocol):
    """Writes the stream a client reads."""

    def write(self, event: Event, /) -> bytes: ...

    def fail(self, message: str, code: str) -> bytes:
        """Ends a stream that has already begun with an error."""
        ...


class Codec(typing.Protocol):
    protocol: Protocol

    def addressed(self, body: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        """Where a request goes, below the service's address, and what of it is sent there."""
        ...

    def read_request(self, body: dict[str, Any]) -> Request:
        """Raises ``RequestError``."""
        ...

    def write_request(self, request: Request, *, reasons_back: bool = False) -> dict[str, Any]:
        """``reasons_back``: the service wants reasoning back with the history, also without a seal."""
        ...

    def read_reply(self, body: dict[str, Any]) -> Iterator[Event]:
        """A whole answer as the events a stream would have brought."""
        ...

    def write_reply(self, reply: Reply, request: Request) -> dict[str, Any]: ...

    def reader(self) -> StreamReader: ...

    def writer(self, request: Request) -> StreamWriter: ...

    def write_error(self, status: int, message: str, code: str) -> dict[str, Any]: ...

    def usage_of(self, body: dict[str, Any]) -> dict[str, Any] | None:
        """The usage object in a whole answer or in one event of a stream."""
        ...

    def only_counts(self, event: ServerEvent) -> bool:
        """Whether an event of a stream carries nothing but token counts, which a client that did not
        ask for them does not expect."""
        ...

    def clean(self, body: dict[str, Any], *, reasons_back: bool = False) -> dict[str, Any]:
        """A request that is passed on in the same protocol, without seals of reasoning that came from
        another one."""
        ...

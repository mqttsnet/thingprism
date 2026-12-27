"""The way from a page to the screen of a window, wherever that window is.

On the server's own computer the screen is a port away. Any other computer is not reachable from here: it
is asked to open a connection to us and joins its screen to it. For whoever looks there is no difference;
both are a ``Line``.

What goes over a line is somebody's work. It is passed on and kept nowhere.
"""

import asyncio
import contextlib
import uuid
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from typing import Protocol

from fastapi import WebSocket, WebSocketDisconnect

from thingprism.runner.screens import known, wire
from thingprism.runner.screens.keys import Key
from thingprism.runner.screens.known import ScreenId
from thingprism.runner.screens.sealing import Messages, NotForUs
from thingprism.runner.screens.wire import Frame, Size

COMES_WITHIN = 15.0
"""How long another computer may take to connect."""


class NoLine(Exception):
    """The computer did not connect, or the screen is gone."""


class Line(Protocol):
    def frames(self) -> AsyncIterator[Frame]: ...

    async def type(self, data: bytes) -> None: ...

    async def paste(self, text: str) -> None: ...

    async def press(self, key: Key) -> None: ...

    async def resize(self, size: Size) -> None: ...


Here = Callable[[uuid.UUID], ScreenId | None]
"""``run id -> its screen`` on the server's own computer."""


@dataclass(eq=False)
class _Remote:
    """The connection another computer opened for one viewer. A message is one frame: letter and content."""

    socket: WebSocket
    messages: Messages
    over: asyncio.Event = field(default_factory=asyncio.Event)

    async def frames(self) -> AsyncIterator[Frame]:
        with contextlib.suppress(WebSocketDisconnect, RuntimeError, NotForUs):
            while True:
                message = self.messages.open(await self.socket.receive_bytes())
                if message:
                    yield message[:1], message[1:]

    async def _send(self, kind: bytes, content: bytes) -> None:
        try:
            await self.socket.send_bytes(self.messages.seal(kind + content))
        except (WebSocketDisconnect, RuntimeError) as exc:
            raise NoLine from exc

    async def type(self, data: bytes) -> None:
        await self._send(wire.INPUT, data)

    async def paste(self, text: str) -> None:
        await self._send(wire.PASTE, text.encode()[: wire.LONGEST])

    async def press(self, key: Key) -> None:
        await self._send(wire.KEY, key.encode())

    async def resize(self, size: Size) -> None:
        await self._send(wire.SIZE, size.model_dump_json().encode())


@dataclass(eq=False)
class _Awaited:
    device_id: uuid.UUID
    came: "asyncio.Future[_Remote]"


class Lines:
    def __init__(self) -> None:
        self._here: Here | None = None
        self._awaited: dict[uuid.UUID, _Awaited] = {}

    def serve(self, here: Here) -> None:
        """Called by the runner of this computer when it starts."""
        self._here = here

    @contextlib.asynccontextmanager
    async def here(self, run_id: uuid.UUID, *, watch: bool = True) -> AsyncIterator[Line]:
        screen = self._here(run_id) if self._here is not None else None
        if screen is None:
            raise NoLine
        try:
            async with known.connect(screen, watch=watch) as connection:
                yield connection
        except OSError as exc:
            raise NoLine from exc

    @contextlib.asynccontextmanager
    async def there(self, device_id: uuid.UUID, ask: Callable[[uuid.UUID], None]) -> AsyncIterator[Line]:
        """``ask(number)`` sends the computer the wish to connect under this number."""
        number = uuid.uuid4()
        awaited = self._awaited[number] = _Awaited(device_id, asyncio.get_running_loop().create_future())
        try:
            await asyncio.to_thread(ask, number)
            async with asyncio.timeout(COMES_WITHIN):
                line = await awaited.came
        except TimeoutError as exc:
            raise NoLine from exc
        finally:
            self._awaited.pop(number, None)
        try:
            yield line
        finally:
            line.over.set()

    async def meet(
        self, device_id: uuid.UUID, number: uuid.UUID, socket: WebSocket, key: bytes | None = None
    ) -> bool:
        """A computer has connected; with ``key`` everything is sealed. Stays until the viewer leaves.
        False: nobody waits for it, or for another computer than this one."""
        awaited = self._awaited.get(number)
        if awaited is None or awaited.device_id != device_id or awaited.came.done():
            return False
        await socket.accept()
        line = _Remote(socket, Messages(key, number, "server"))
        awaited.came.set_result(line)
        await line.over.wait()
        return True


lines = Lines()
"""One for the process, like the live channel: there is one process."""

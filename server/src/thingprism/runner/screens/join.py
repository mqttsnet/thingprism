"""Another computer's side of a view: it connects a window's screen to the server that asked for it.

The connection goes out from here, so nothing on this computer has to be reachable from outside. It says
who it is as the runner's requests do (``link.HttpLink``): by the token over HTTPS, else by a proof, and
then everything is sealed. It ends with the viewer, with the window, or with the server.
"""

import asyncio
import contextlib
import uuid
from collections.abc import Mapping
from urllib.parse import urlsplit, urlunsplit

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import WebSocketException

from . import known, wire
from .known import Connection, ScreenId
from .sealing import ADDED, PROOF, Messages, NotForUs, prove
from .wire import Size

FROM_VIEWER = (wire.INPUT, wire.PASTE, wire.KEY, wire.SIZE)


def address(server: str, number: uuid.UUID) -> str:
    parts = urlsplit(server.rstrip("/"))
    scheme = "wss" if parts.scheme == "https" else "ws"
    return urlunsplit((scheme, parts.netloc, f"{parts.path}/api/runner/screens/{number}", "", ""))


async def join(
    server: str,
    who: Mapping[str, str],
    key: bytes | None,
    number: uuid.UUID,
    screen: ScreenId,
    *,
    watch: bool,
) -> None:
    """Until one side is gone. A connection that does not come about is the viewer's to notice."""
    headers = {**who, PROOF: prove(key, number)} if key is not None else dict(who)
    messages = Messages(key, number, "computer")
    with contextlib.suppress(WebSocketException, OSError, TimeoutError, NotForUs):
        async with (
            connect(
                address(server, number),
                additional_headers=headers,
                max_size=wire.LONGEST + 1 + ADDED,
                open_timeout=10,
            ) as socket,
            known.connect(screen, watch=watch) as connection,
        ):
            ways = [
                asyncio.create_task(_out(connection, socket, messages)),
                asyncio.create_task(_in(socket, connection, messages)),
            ]
            await asyncio.wait(ways, return_when=asyncio.FIRST_COMPLETED)
            for way in ways:
                way.cancel()
            await asyncio.gather(*ways, return_exceptions=True)


async def _out(connection: Connection, socket: ClientConnection, messages: Messages) -> None:
    async for kind, content in connection.frames():
        await socket.send(messages.seal(kind + content))
        if kind == wire.ENDED:
            return


async def _in(socket: ClientConnection, connection: Connection, messages: Messages) -> None:
    async for received in socket:
        if isinstance(received, str):
            return
        message = messages.open(received)
        if message[:1] not in FROM_VIEWER:
            continue
        kind, content = message[:1], message[1:]
        if kind == wire.SIZE:
            await connection.resize(Size.model_validate_json(content))
        else:
            await connection.send(kind, content)

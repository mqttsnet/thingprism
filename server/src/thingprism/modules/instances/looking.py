"""A window's screen for whoever looks at it from elsewhere, and what they type.

Everything passes through. What is written down is only that somebody typed into a window, once for each
time they look, and never what.
"""

import asyncio
import base64
import contextlib
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass

from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session, sessionmaker

from thingprism.core.errors import AppError, Conflict
from thingprism.modules.devices import service as devices
from thingprism.modules.devices.service import Line, NoLine
from thingprism.modules.workspace.service import WorkspaceContext
from thingprism.runner.protocol import Kind
from thingprism.runner.screens import wire
from thingprism.runner.screens.wire import Size

from . import telling, windows
from .actions import OPEN
from .reasons import reason
from .screen_schemas import ScreenEvent, ScreenInput

LOOK_AGAIN_SECONDS = 20.0
"""How often it is asked again whether this person may still look."""
SAME_VISIT_SECONDS = 600.0
Factory = sessionmaker[Session]


@dataclass(frozen=True, slots=True)
class _Place:
    device_id: uuid.UUID
    run_id: uuid.UUID
    here: bool
    by: uuid.UUID
    """Who looks, and types."""


def _place(session: Session, ctx: WorkspaceContext, instance_id: uuid.UUID) -> _Place:
    """Raises unless this person may use the window's computer, and the window has a screen."""
    row = windows.mine(session, ctx, instance_id)
    if row.state not in OPEN or row.run_id is None or row.device_id is None:
        raise Conflict.because(reason("window_not_running"))
    if not row.screen:
        raise Conflict.because(reason("no_screen"))
    device = devices.get(session, ctx.workspace_id, row.device_id)
    return _Place(row.device_id, row.run_id, device.kind == "embedded", ctx.user.id)


class Looking:
    """The open views of this process. Typing goes over the line somebody looks through, so that it stays
    in order; without one a line is made for the moment."""

    def __init__(self, factory: Factory) -> None:
        self._factory = factory
        self._open: dict[tuple[uuid.UUID, uuid.UUID], Line] = {}
        self._typed: dict[tuple[uuid.UUID, uuid.UUID], float] = {}

    async def _where(self, ctx: WorkspaceContext, instance_id: uuid.UUID) -> _Place:
        def look() -> _Place:
            with self._factory() as session:
                return _place(session, ctx, instance_id)

        return await run_in_threadpool(look)

    @contextlib.asynccontextmanager
    async def _line(self, place: _Place, *, watch: bool) -> AsyncIterator[Line]:
        def ask(number: uuid.UUID) -> None:
            payload = {"run_id": str(place.run_id), "number": str(number), "watch": watch}
            with self._factory.begin() as session:
                devices.send(session, place.device_id, Kind.SCREEN_OPEN, payload, None, by=place.by)

        way = (
            devices.lines.here(place.run_id, watch=watch)
            if place.here
            else devices.lines.there(place.device_id, ask)
        )
        async with way as line:
            yield line

    # ------------------------------------------------------------ looking

    async def computer_of(self, ctx: WorkspaceContext, instance_id: uuid.UUID) -> uuid.UUID:
        """Whose rights decide who may look."""
        return (await self._where(ctx, instance_id)).device_id

    async def watch(self, ctx: WorkspaceContext, instance_id: uuid.UUID) -> AsyncIterator[ScreenEvent]:
        """Raises before the first event when it cannot be shown. The stream may stay open for hours. That
        its viewer signs out, or may not use the computer any more, is noticed elsewhere
        (``core.signed_in``); whether the window is still there and theirs is asked here again and again."""
        place = await self._where(ctx, instance_id)
        key = (ctx.user.id, instance_id)
        try:
            async with self._line(place, watch=True) as line:
                self._open[key] = line
                try:
                    with telling.in_front(*key):
                        async for event in self._events(ctx, instance_id, place, line):
                            yield event
                finally:
                    if self._open.get(key) is line:
                        del self._open[key]
        except NoLine:
            raise Conflict.because(reason("screen_not_reached")) from None

    async def _events(
        self, ctx: WorkspaceContext, instance_id: uuid.UUID, place: _Place, line: Line
    ) -> AsyncIterator[ScreenEvent]:
        frames = line.frames()
        asked = time.monotonic()
        coming = asyncio.ensure_future(anext(frames, None))
        try:
            while True:
                done, _ = await asyncio.wait({coming}, timeout=LOOK_AGAIN_SECONDS)
                if time.monotonic() - asked > LOOK_AGAIN_SECONDS:
                    asked = time.monotonic()
                    if not await self._still(ctx, instance_id, place):
                        return
                if not done:
                    yield ScreenEvent(kind="output", data="")  # keeps proxies from closing the connection
                    continue
                frame = coming.result()
                if frame is None:
                    return
                if (event := _event(*frame)) is not None:
                    yield event
                    if event.kind == "ended":
                        return
                coming = asyncio.ensure_future(anext(frames, None))
        finally:
            coming.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await coming

    async def _still(self, ctx: WorkspaceContext, instance_id: uuid.UUID, place: _Place) -> bool:
        def look() -> bool:
            with self._factory() as session, contextlib.suppress(AppError):
                return _place(session, ctx, instance_id) == place
            return False

        return await run_in_threadpool(look)

    # ------------------------------------------------------------ typing

    async def type(self, ctx: WorkspaceContext, instance_id: uuid.UUID, data: ScreenInput) -> None:
        async def send(line: Line) -> None:
            if data.raw is not None:
                await line.type(data.raw.encode())
            elif data.key is not None:
                await line.press(data.key)
            elif data.text is not None:
                await line.paste(data.text)

        # First, so that nothing can be typed without a record of it.
        await self._note(ctx, instance_id)
        await self._send(ctx, instance_id, send)

    async def resize(self, ctx: WorkspaceContext, instance_id: uuid.UUID, size: Size) -> None:
        await self._send(ctx, instance_id, lambda line: line.resize(size))

    async def _send(self, ctx: WorkspaceContext, instance_id: uuid.UUID, send) -> None:
        place = await self._where(ctx, instance_id)
        try:
            line = self._open.get((ctx.user.id, instance_id))
            if line is not None:
                with contextlib.suppress(NoLine, OSError):
                    await send(line)
                    return
            async with self._line(place, watch=False) as line:
                await send(line)
        except (NoLine, OSError):
            raise Conflict.because(reason("screen_not_reached")) from None

    async def _note(self, ctx: WorkspaceContext, instance_id: uuid.UUID) -> None:
        key, now = (ctx.user.id, instance_id), time.monotonic()
        before = self._typed.get(key)
        if before is not None and now - before < SAME_VISIT_SECONDS:
            self._typed[key] = now
            return

        def write() -> None:
            with self._factory.begin() as session:
                windows.record(session, ctx, "instance.typed", windows.get(session, ctx, instance_id))

        await self._where(ctx, instance_id)  # raises before anything is written down
        await run_in_threadpool(write)
        self._typed[key] = now


def _event(kind: bytes, content: bytes) -> ScreenEvent | None:
    if kind == wire.OUTPUT:
        return ScreenEvent(kind="output", data=base64.b64encode(content).decode())
    if kind == wire.CLEAR:
        return ScreenEvent(kind="clear")
    if kind == wire.ENDED:
        return ScreenEvent(kind="ended")
    if kind == wire.SIZE:
        size = Size.model_validate_json(content)
        return ScreenEvent(kind="size", cols=size.cols, rows=size.rows)
    return None

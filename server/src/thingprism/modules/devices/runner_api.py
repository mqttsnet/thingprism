"""The runner protocol over HTTP, for ``thingprism runner`` and paired computers.

A runner signs in with ``Authorization: Bearer <token>``, given to it once when it was paired.
"""

import asyncio
import contextlib
import time
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request, WebSocket, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES, AppError, TooManyRequests, Unauthorized
from thingprism.core.ratelimit import RateLimit
from thingprism.core.security import token_digest
from thingprism.runner.link import DEVICE
from thingprism.runner.protocol import (
    PROTOCOL,
    Ask,
    CommandResult,
    Happened,
    Hello,
    OpenHere,
    Welcome,
    WindowHere,
    WindowsHere,
    Work,
)
from thingprism.runner.screens.sealing import PROOF, proven

from . import service
from .lines import lines
from .models import Device
from .reasons import reason

BELL_SECONDS = 0.2

router = APIRouter(prefix="/api/runner", tags=["runner"], responses=ERROR_RESPONSES)


def current_device(request: Request, authorization: Annotated[str, Header()] = "") -> uuid.UUID:
    """Not with the session of the request: a computer that waits for work would keep it, and with it the
    turn of somebody else (``core.db.TURNS``)."""
    sealed: uuid.UUID | None = getattr(request.state, "sealed_device", None)
    if sealed is not None:  # its messages have proven who it is (sealed_requests.py)
        return sealed
    factory: sessionmaker[Session] = request.app.state.session_factory
    with factory() as session:
        return _by_token(session, authorization)


def _by_token(session: Session, authorization: str) -> uuid.UUID:
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() == "bearer" and token.strip():
        digest = token_digest(token.strip())
        device_id = session.scalar(select(Device.id).where(Device.token_digest == digest))
        if device_id is not None:
            return device_id
    raise Unauthorized("这台电脑已经断开，请重新连接", code="invalid_runner_token")


DeviceID = Annotated[uuid.UUID, Depends(current_device)]


@router.post("/hello", operation_id="runnerHello")
def hello(device_id: DeviceID, session: DB, data: Hello) -> Welcome:
    if data.protocol != PROTOCOL:
        why = service.turned_away(session, device_id, data)
        session.commit()  # the request fails and rolls back; the page has to say why the computer is gone
        raise AppError.because(why)
    row = service.greet(session, device_id, data)
    return Welcome(device_id=row.id, workspace_id=row.workspace_id, name=row.name)


@router.post("/ask", operation_id="runnerAsk")
async def ask(device_id: DeviceID, data: Ask, request: Request) -> Work:
    """Long poll: returns as soon as there is something to do, or after ``wait_seconds``. Waiting holds
    neither a thread nor a database connection, so many computers can wait at once."""
    factory: sessionmaker[Session] = request.app.state.session_factory

    def look() -> Work:
        with factory.begin() as session:
            service.seen(session, device_id)
            return service.next_commands(session, device_id, data)

    deadline = time.monotonic() + data.wait_seconds
    keep_awake: bool | None = None
    while True:
        rung = service.bell.count(device_id)
        work = await run_in_threadpool(look)
        if work.commands or (keep_awake is not None and work.keep_awake != keep_awake):
            return work
        keep_awake = work.keep_awake
        while service.bell.count(device_id) == rung:
            if time.monotonic() >= deadline:
                return work
            await asyncio.sleep(BELL_SECONDS)


@router.post("/answer", operation_id="runnerAnswer", status_code=status.HTTP_204_NO_CONTENT)
def answer(device_id: DeviceID, session: DB, data: CommandResult) -> None:
    service.answer(session, device_id, data)


@router.post("/happened", operation_id="runnerHappened", status_code=status.HTTP_204_NO_CONTENT)
def happened(device_id: DeviceID, session: DB, data: Happened) -> None:
    service.happened(session, device_id, data)


LOOKS, OPENS = RateLimit(120, 60), RateLimit(20, 60)
"""How often one computer may ask for its windows, and have one opened, in a minute."""


def _counted(limit: RateLimit, device_id: uuid.UUID) -> None:
    if wait := limit.wait(str(device_id)):
        raise TooManyRequests.because(reason("too_often_from_here", seconds=wait))
    limit.hit(str(device_id))


@router.post("/windows", operation_id="runnerWindows")
def windows(device_id: DeviceID, session: DB) -> WindowsHere:
    """The windows of this one computer that its owner may open now: for ``thingprism open``."""
    _counted(LOOKS, device_id)
    return service.windows().here(session, device_id)


@router.post("/windows/open", operation_id="runnerOpenWindow")
def open_window(device_id: DeviceID, session: DB, data: OpenHere) -> WindowHere:
    """Open one of them, with every check of the page's button. Together with the list this is all a person
    can do with the token of a computer."""
    _counted(OPENS, device_id)
    return service.windows().open_here(session, device_id, data.window_id)


@router.websocket("/screens/{number}")
async def join_screen(socket: WebSocket, number: uuid.UUID) -> None:
    """A computer connects a window's screen, because somebody here asked to see it. Under a number nobody
    waits for, or when it is another computer, it is turned away before it is accepted."""
    factory: sessionmaker[Session] = socket.app.state.session_factory

    def who() -> tuple[uuid.UUID, bytes | None] | None:
        with factory() as session, contextlib.suppress(Unauthorized, ValueError):
            if DEVICE not in socket.headers:
                return _by_token(session, socket.headers.get("authorization", "")), None
            device_id = uuid.UUID(socket.headers[DEVICE])
            key = service.channel_key(session, device_id)
            if key is not None and proven(key, number, socket.headers.get(PROOF, "")):
                return device_id, key
        return None

    found = await run_in_threadpool(who)
    if found is None or not await lines.meet(found[0], number, socket, found[1]):
        await socket.close(code=1008)

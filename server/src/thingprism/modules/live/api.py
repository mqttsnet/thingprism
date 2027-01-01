"""``GET /live``: the events of a workspace as they happen (server-sent events). See ``core/live.py``."""

import time
import uuid
from collections.abc import AsyncIterator
from functools import reduce
from operator import or_
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import Field, RootModel, create_model

from thingprism.core import live
from thingprism.core.errors import ERROR_RESPONSES
from thingprism.core.signed_in import while_signed_in
from thingprism.modules.devices import service as devices
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.schemas import Role
from thingprism.modules.workspace.service import WorkspaceContext, require_role

Member = Annotated[WorkspaceContext, Depends(require_role(Role.VIEWER))]

STREAM_SECONDS = 55.0
"""A stream ends by itself and the browser opens the next one, which goes on where this one stopped: so
no connection outlives a restart, and a member who was removed or got another role is asked again."""
BEAT_SECONDS = 15.0
"""Proxies close a connection on which nothing happens."""
DEVICES_SECONDS = 5.0


def router() -> APIRouter:
    """Made when the app is put together, because only then every module has defined its events."""
    found = APIRouter(prefix="/api/workspaces/{workspace_id}", tags=["live"], responses=ERROR_RESPONSES)
    every: Any = reduce(or_, live.kinds().values())
    event = create_model("LiveEvent", __base__=RootModel[Annotated[every, Field(discriminator="kind")]])
    found.add_api_route(
        "/live",
        stream_live,
        methods=["GET"],
        operation_id="streamLive",
        response_class=StreamingResponse,
        responses={200: {"model": event, "description": "``LiveEvent`` as server-sent events"}},
    )
    return found


async def stream_live(
    ctx: Member,
    request: Request,
    after: Annotated[str | None, Query(max_length=40)] = None,
    last_event_id: Annotated[str | None, Header()] = None,
) -> StreamingResponse:
    """What happens in the workspace while the page is open. The browser reconnects by itself and says
    what it heard last; ``live.again`` means that it may have missed something. ``after``: for the first
    time, the ``X-ThingPrism-Live`` of what the page has read."""
    hears = _Hears(ctx, request.app.state.session_factory)

    async def events() -> AsyncIterator[str]:
        async with live.channel.listen(ctx.workspace_id, last_event_id or after) as listener:
            until = time.monotonic() + STREAM_SECONDS
            # An ID without data is no event, but the browser remembers it for the next connection.
            yield f"retry: 1000\nid: {listener.since}\n\n"
            while (left := until - time.monotonic()) > 0:
                news = await live.channel.next(listener, min(left, BEAT_SECONDS))
                if news.again:
                    yield f"data: {live.Again().model_dump_json()}\n\n"
                for sent in news.sent:
                    if await hears(sent.told):
                        yield f"id: {live.channel.id_of(sent)}\ndata: {sent.told.event.model_dump_json()}\n\n"
                yield f"id: {news.upto}\n\n"

    return StreamingResponse(
        while_signed_in(request, events()),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


class _Hears:
    """Whether this member may hear an event."""

    def __init__(self, ctx: WorkspaceContext, factory: Any) -> None:
        self._ctx = ctx
        self._factory = factory
        self._held = workspace.permissions_of(ctx)
        self._devices: set[uuid.UUID] = set()
        self._asked_at = float("-inf")

    async def __call__(self, told: live.Told) -> bool:
        if told.permission is not None and told.permission not in self._held:
            return False
        if told.user_id is not None and told.user_id != self._ctx.user.id:
            return False
        if told.device_id is None:
            return True
        if time.monotonic() - self._asked_at > DEVICES_SECONDS:
            self._devices = await run_in_threadpool(self._usable)
            self._asked_at = time.monotonic()
        return told.device_id in self._devices

    def _usable(self) -> set[uuid.UUID]:
        with self._factory() as session:
            return devices.usable_by(session, self._ctx)

import asyncio
import time
import uuid
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response, StreamingResponse
from sqlalchemy.orm import Session

from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES
from thingprism.core.signed_in import while_signed_in
from thingprism.core.trace import LogArea, LogLevel
from thingprism.modules.accounts import service as accounts
from thingprism.modules.devices import service as devices
from thingprism.modules.identity import service as identity
from thingprism.modules.workspace.service import WorkspaceContext, require_permission

from . import files, service
from .schemas import LogEventOut, LogPage, LogSettingsIO, TechnicalPage

router = APIRouter(prefix="/api/workspaces/{workspace_id}", tags=["logs"], responses=ERROR_RESPONSES)
Reader = Annotated[WorkspaceContext, Depends(require_permission("logs.read"))]
Manager = Annotated[WorkspaceContext, Depends(require_permission("logs.manage"))]

STREAM_SECONDS = 55
"""A stream ends by itself and the browser opens the next one: so no connection outlives a restart of
the server, and a member who was removed does not go on listening."""
LOOK_EVERY = 1.0


def _hidden(session: Session, ctx: WorkspaceContext) -> set[uuid.UUID]:
    """Computers of other members, which this one may not look into."""
    others = {d.id for d in devices.listing(session, ctx)} - devices.usable_by(session, ctx)
    return others | accounts.hidden_from(session, ctx)


@router.get("/logs", operation_id="listLogs")
def list_logs(
    ctx: Reader,
    session: DB,
    request: Request,
    level: LogLevel = "info",
    area: LogArea | None = None,
    ref: uuid.UUID | None = None,
    q: Annotated[str, Query(max_length=200)] = "",
    before: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> LogPage:
    """What happened, newest first. ``level`` includes everything worse; ``ref`` keeps what is about one
    account, pool, window, proxy, device or app; ``q`` searches texts, codes, reasons and trace IDs."""
    request.app.state.log_keeper.flush()
    return service.list_events(
        session,
        ctx,
        hidden=_hidden(session, ctx),
        level=level,
        area=area,
        ref=ref,
        query=q.strip(),
        before=before,
        limit=limit,
    )


@router.delete("/logs", status_code=204, operation_id="clearLogs")
def clear_logs(ctx: Manager, session: DB) -> None:
    """Forget the workspace's log. The audit log (操作记录) stays."""
    service.clear(session, ctx)


@router.get("/logs/traces/{trace_id}", operation_id="getTrace")
def get_trace(trace_id: str, ctx: Reader, session: DB, request: Request) -> list[LogEventOut]:
    """One action from beginning to end, on the server and on the computer it ran on."""
    request.app.state.log_keeper.flush()
    return service.read_trace(session, ctx, trace_id, hidden=_hidden(session, ctx))


@router.get(
    "/logs/stream",
    operation_id="streamLogs",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}, "description": "``LogEventOut`` as events"}},
)
async def stream_logs(
    ctx: Reader,
    request: Request,
    last_event_id: Annotated[str | None, Header()] = None,
) -> StreamingResponse:
    """New events as they come in (server-sent events). The browser reconnects by itself and says where
    it was."""
    factory = request.app.state.session_factory

    def look(last: uuid.UUID | None) -> list[LogEventOut]:
        with factory() as session:
            return service.after(session, ctx, last, hidden=_hidden(session, ctx))

    def begin() -> uuid.UUID | None:
        with factory() as session:
            return service.newest_id(session, ctx.workspace_id)

    async def events() -> AsyncIterator[str]:
        last = _event_id(last_event_id) or await run_in_threadpool(begin)
        until = time.monotonic() + STREAM_SECONDS
        yield "retry: 1000\n\n"
        while time.monotonic() < until and not await request.is_disconnected():
            for event in await run_in_threadpool(look, last):
                last = event.id
                yield f"id: {event.id}\ndata: {event.model_dump_json()}\n\n"
            await asyncio.sleep(LOOK_EVERY)

    return StreamingResponse(
        while_signed_in(request, events()),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


def _event_id(value: str | None) -> uuid.UUID | None:
    try:
        return uuid.UUID(value) if value else None
    except ValueError:
        return None


@router.get("/logs/technical", operation_id="listTechnicalLogs")
def list_technical_logs(
    _: Manager,
    __: identity.SuperAdmin,
    request: Request,
    process: Annotated[str | None, Query(pattern=r"^[a-z\-]{1,20}$")] = None,
    q: Annotated[str, Query(max_length=200)] = "",
    before: Annotated[str | None, Query(max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
) -> TechnicalPage:
    """The programs' own log files, newest first. They are those of the whole server, so they tell of every
    workspace: only for whoever runs it."""
    data_dir = request.app.state.settings.data_dir
    return files.read(data_dir, process=process, query=q.strip(), before=before, limit=limit)


@router.post(
    "/logs/export",
    operation_id="exportLogs",
    response_class=Response,
    responses={200: {"content": {"application/zip": {}}, "description": "Events and technical logs"}},
)
def export_logs(ctx: Manager, session: DB, request: Request) -> Response:
    """A zip to send to whoever helps. It holds no secrets and no content of conversations."""
    request.app.state.log_keeper.flush()
    data_dir = request.app.state.settings.data_dir
    name, data = service.export(session, ctx, data_dir, hidden=_hidden(session, ctx))
    return Response(
        data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"},
    )


@router.get("/log-settings", operation_id="getLogSettings")
def get_log_settings(ctx: Reader, session: DB) -> LogSettingsIO:
    return service.get_settings(session, ctx)


@router.put("/log-settings", operation_id="putLogSettings")
def put_log_settings(data: LogSettingsIO, ctx: Manager, session: DB) -> LogSettingsIO:
    return service.save_settings(session, ctx, data)

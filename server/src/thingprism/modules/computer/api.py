"""``/api/computer/servers``: this computer works for other servers as well (``runner/connections.py``).

These routes are about the computer ThingPrism runs on, not about a workspace, so they are for whoever
runs this installation. A server in a container is nobody's computer and has none of this.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, status

from thingprism.core.errors import ERROR_RESPONSES, AppError, Conflict, NotFound
from thingprism.modules.identity.service import SuperAdmin
from thingprism.runner.connections import Connection
from thingprism.runner.joining import JoinRefused, encrypted
from thingprism.runner.workers import Workers

from .schemas import ServerLeft, ServerLink, ServerLook, ServerOut

router = APIRouter(prefix="/api/computer/servers", tags=["computer"], responses=ERROR_RESPONSES)


def _workers(request: Request, _: SuperAdmin) -> Workers:
    workers: Workers | None = request.app.state.workers
    if workers is None:
        raise Conflict("这是一台服务器，不能再连接到别的服务器", code="computer_is_server")
    return workers


Here = Annotated[Workers, Depends(_workers)]


@router.get("", operation_id="listServers")
def list_servers(here: Here) -> list[ServerOut]:
    return [_out(here, one) for one in here.connections.all()]


@router.post("/look", operation_id="lookAtServer")
def look(here: Here, data: ServerLink) -> ServerLook:
    """Where a link leads. Nothing is connected and the link can still be used: ask the person now."""
    try:
        found, about = here.connections.look(data.link)
    except JoinRefused as exc:
        raise AppError.because(exc.reason) from None
    return ServerLook(
        address=found.server,
        workspace=about.workspace,
        person=about.person,
        version=about.version,
        encrypted=encrypted(found.server),
    )


@router.post("", operation_id="joinServer", status_code=status.HTTP_201_CREATED)
def join(here: Here, data: ServerLink) -> ServerOut:
    try:
        made = here.connections.join(data.link)
    except JoinRefused as exc:
        raise AppError.because(exc.reason) from None
    here.begin(made)
    return _out(here, made)


@router.delete("/{server_id}", operation_id="leaveServer")
def leave(here: Here, server_id: str, forget: bool = False) -> ServerLeft:
    """``forget``: the sign-ins made for it are deleted too, which cannot be undone."""
    found = here.connections.get(server_id)
    if found is None:
        raise NotFound("没有这个连接", code="server_not_connected")
    here.rest(found.id)
    try:
        left = here.connections.leave(found, forget=forget)
    except JoinRefused as exc:
        here.begin(found)
        raise Conflict.because(exc.reason) from None
    return ServerLeft(**left.model_dump())


def _out(here: Workers, one: Connection) -> ServerOut:
    now = here.connections.state(one.id)
    return ServerOut(
        id=one.id,
        address=one.server,
        workspace=one.workspace,
        workspace_id=one.workspace_id,
        person=one.person,
        state=now.state,
        reason=now.reason,
        since=now.since,
        accounts=here.connections.accounts(one.id),
        folder=str(here.connections.folder(one.id)),
    )

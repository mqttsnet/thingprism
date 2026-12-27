import uuid
from datetime import timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, status

from thingprism.core.db import DB, utcnow
from thingprism.core.errors import ERROR_RESPONSES
from thingprism.modules.workspace.schemas import Feature
from thingprism.modules.workspace.service import WorkspaceContext, require_permission, requires_feature

from . import asking, service
from .models import ToolkitDevice
from .schemas import (
    ToolkitCheckIn,
    ToolkitColumn,
    ToolkitColumnResult,
    ToolkitItemDetail,
    ToolkitItemIn,
    ToolkitItemOut,
    ToolkitItemUpdate,
    ToolkitKind,
    ToolkitPreview,
    ToolkitSourceIn,
    ToolkitSourceOut,
    ToolkitSwitch,
    ToolkitSynced,
    ToolkitUnify,
)

router = APIRouter(
    prefix="/api/workspaces/{workspace_id}/toolkit",
    tags=["toolkit"],
    responses=ERROR_RESPONSES,
    dependencies=[Depends(requires_feature(Feature.ACCOUNTS))],
)
Reader = Annotated[WorkspaceContext, Depends(require_permission("toolkit.read"))]
User = Annotated[WorkspaceContext, Depends(require_permission("toolkit.manage"))]

LOOK_AGAIN = timedelta(seconds=30)
"""Opening the page looks at the files again when the last look is older than this."""


def _device(ctx: Reader, session: DB, device_id: uuid.UUID | None = None) -> uuid.UUID:
    """``device_id``: which computer; empty: this server's own, or the member's."""
    return asking.device_for(session, ctx, device_id)


def _transport(request: Request) -> Any:
    return request.app.state.outbound.transport


Device = Annotated[uuid.UUID, Depends(_device)]
Transport = Annotated[Any, Depends(_transport)]


@router.get("", operation_id="listToolkit")
def list_items(
    ctx: Reader, session: DB, device_id: Device, kind: ToolkitKind | None = None
) -> list[ToolkitItemOut]:
    """What the tools on a computer have, whoever installed it, and what the workspace offers besides.
    When the last look at the files is a while ago, a new one starts meanwhile."""
    place = session.get(ToolkitDevice, device_id)
    if place is None or place.synced_at is None or place.synced_at < utcnow() - LOOK_AGAIN:
        asking.ask_soon(session, ctx.workspace_id, device_id)
    return service.list_items(session, ctx, device_id, kind)


@router.post("/check", operation_id="checkToolkit")
def check(
    data: ToolkitCheckIn, ctx: User, session: DB, device_id: Device, transport: Transport
) -> ToolkitPreview:
    """What is in a pasted text, before it is added. An MCP server is started once on the computer."""
    return service.check(session, ctx, device_id, data, transport)


@router.post("", status_code=status.HTTP_201_CREATED, operation_id="addToolkitItem")
def add(
    data: ToolkitItemIn, ctx: User, session: DB, device_id: Device, transport: Transport
) -> ToolkitItemOut:
    return service.add(session, ctx, device_id, data, transport)


@router.put("/columns", operation_id="switchToolkitColumn")
def switch_column(data: ToolkitColumn, ctx: User, session: DB, device_id: Device) -> ToolkitColumnResult:
    """Everything of a kind for one tool."""
    return service.switch_column(session, ctx, device_id, data)


@router.get("/sources", operation_id="listToolkitSources")
def list_sources(ctx: Reader, session: DB, device_id: Device) -> list[ToolkitSourceOut]:
    return service.list_sources(session, ctx, device_id)


@router.put("/sources", operation_id="saveToolkitSources")
def save_sources(
    data: list[ToolkitSourceIn], ctx: User, session: DB, device_id: Device
) -> list[ToolkitSourceOut]:
    """Places that are switched off are left out of the list; their files are not touched."""
    service.save_sources(session, ctx, data)
    return service.list_sources(session, ctx, device_id)


@router.post("/sync", operation_id="syncToolkit")
def sync(ctx: User, session: DB, device_id: Device) -> ToolkitSynced:
    """Look at the files now and wait for it."""
    return service.sync(session, ctx, device_id)


@router.get("/{item_id}", operation_id="getToolkitItem")
def get_item(item_id: uuid.UUID, ctx: Reader, session: DB) -> ToolkitItemDetail:
    return service.read(session, ctx, item_id)


@router.patch("/{item_id}", operation_id="updateToolkitItem")
def update(item_id: uuid.UUID, data: ToolkitItemUpdate, ctx: User, session: DB) -> ToolkitItemOut:
    return service.update(session, ctx, item_id, data)


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT, operation_id="deleteToolkitItem")
def delete(item_id: uuid.UUID, ctx: User, session: DB) -> None:
    service.delete(session, ctx, item_id)


@router.put("/{item_id}/enabled", operation_id="switchToolkitItem")
def switch(
    item_id: uuid.UUID, data: ToolkitSwitch, ctx: User, session: DB, device_id: uuid.UUID | None = None
) -> ToolkitItemOut:
    """For one tool. Something of the workspace is put on the computer first, and the answer is the
    computer's own entry."""
    return service.switch(session, ctx, item_id, data, device_id)


@router.post("/{item_id}/update", operation_id="renewToolkitItem")
def renew(item_id: uuid.UUID, ctx: User, session: DB, transport: Transport) -> ToolkitItemOut:
    """The newest version of a skill from GitHub."""
    return service.renew(session, ctx, item_id, transport)


@router.post("/{item_id}/test", operation_id="testToolkitItem")
def test(item_id: uuid.UUID, ctx: User, session: DB, device_id: uuid.UUID | None = None) -> ToolkitItemOut:
    """Start or call an MCP server once and list what it can do."""
    return service.test(session, ctx, item_id, device_id)


@router.post("/{item_id}/unify", operation_id="unifyToolkitItem")
def unify(item_id: uuid.UUID, data: ToolkitUnify, ctx: User, session: DB) -> ToolkitItemOut:
    """Give every tool the same form of it."""
    return service.unify(session, ctx, item_id, data)

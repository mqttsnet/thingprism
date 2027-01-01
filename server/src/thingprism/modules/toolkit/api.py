import html
import uuid
from datetime import timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import HTMLResponse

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
    ToolkitRenewed,
    ToolkitRenewIn,
    ToolkitSignInOut,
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
returning = APIRouter(prefix="/api/toolkit", tags=["toolkit"])
"""Where a browser comes back to. Its secret is in the address (``sign_ins``)."""

_PAGE = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>{title} · ThingPrism</title>
<meta name="viewport" content="width=device-width"><meta name="color-scheme" content="light dark">
<body style="font:16px/1.6 system-ui;display:grid;place-content:center;min-height:90vh;text-align:center">
<h1 style="font-size:22px;margin:0">{title}</h1><p>{text}</p><p lang="en" style="opacity:.7">{english}</p>
"""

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
def renew(
    item_id: uuid.UUID, ctx: User, session: DB, transport: Transport, data: ToolkitRenewIn | None = None
) -> ToolkitRenewed:
    """The newest version of a skill from GitHub. Refused with ``toolkit_changed_here`` and the files in
    ``details`` when somebody has changed it since, unless these may be replaced."""
    return service.renew(session, ctx, item_id, transport, replace=data is not None and data.replace)


@router.post("/{item_id}/test", operation_id="testToolkitItem")
def test(item_id: uuid.UUID, ctx: User, session: DB, device_id: uuid.UUID | None = None) -> ToolkitItemOut:
    """Start or call an MCP server once and list what it can do."""
    return service.test(session, ctx, item_id, device_id)


@router.post("/{item_id}/sign-in", operation_id="signInToToolkitItem")
def sign_in(item_id: uuid.UUID, ctx: User, session: DB, request: Request) -> ToolkitSignInOut:
    """Sign ThingPrism in at an MCP server that asks for it. This sign-in is for reading which tools it
    has and for offering it through the gateway; the official tools sign in themselves."""
    base = request.app.state.settings.public_url or str(request.base_url)
    return service.sign_in(session, ctx, item_id, base)


@router.delete("/{item_id}/sign-in", operation_id="signOutOfToolkitItem")
def sign_out(item_id: uuid.UUID, ctx: User, session: DB) -> ToolkitItemOut:
    return service.sign_out(session, ctx, item_id)


@returning.get("/sign-in", include_in_schema=False)
def came_back(request: Request) -> HTMLResponse:
    """The browser, back from the server's own page. Perhaps nobody is signed in to ThingPrism in it, so
    it learns only whether it worked."""
    why = service.came_back(request.app.state.session_factory, dict(request.query_params))
    title, text, english = (
        ("登录完成", "可以关闭这个页面，回到 ThingPrism。", "Signed in. You can close this page.")
        if why is None
        else ("没有登录成功", why.text, "The sign-in did not work. Go back to ThingPrism and try again.")
    )
    page = _PAGE.format(title=html.escape(title), text=html.escape(text), english=html.escape(english))
    return HTMLResponse(page, 200 if why is None else 400, {"Cache-Control": "no-store"})


@router.post("/{item_id}/unify", operation_id="unifyToolkitItem")
def unify(item_id: uuid.UUID, data: ToolkitUnify, ctx: User, session: DB) -> ToolkitItemOut:
    """Give every tool the same form of it."""
    return service.unify(session, ctx, item_id, data)

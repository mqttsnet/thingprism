import uuid
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import FileResponse, RedirectResponse

from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES
from thingprism.modules.identity.service import OptionalUser
from thingprism.modules.workspace.schemas import Feature, Role
from thingprism.modules.workspace.service import WorkspaceContext, require_role, requires_feature

from . import service
from .schemas import (
    ChannelSettingsIn,
    ChannelSettingsOut,
    ConnectionOut,
    ConnectStart,
    OfficialAppIn,
    OfficialAppOut,
    PasswordConnectIn,
    TargetIn,
)

router = APIRouter(
    dependencies=[Depends(requires_feature(Feature.ACCOUNTS))],
    prefix="/api/workspaces/{workspace_id}",
    tags=["channels"],
    responses=ERROR_RESPONSES,
)
public = APIRouter(prefix="/api/channels", tags=["channels"], responses=ERROR_RESPONSES)
Viewer = Annotated[WorkspaceContext, Depends(require_role(Role.VIEWER))]
Operator = Annotated[WorkspaceContext, Depends(require_role(Role.OPERATOR))]
Admin = Annotated[WorkspaceContext, Depends(require_role(Role.ADMIN))]


def _deps(request: Request) -> service.Deps:
    return request.app.state.channel_deps


Deps = Annotated[service.Deps, Depends(_deps)]


@router.get("/channels/apps", operation_id="listOfficialApps")
def list_apps(ctx: Viewer, session: DB) -> list[OfficialAppOut]:
    """Platforms published through their official APIs, and whether the workspace has set them up."""
    return service.list_apps(session, ctx)


@router.put("/channels/apps/{platform}", operation_id="saveOfficialApp")
def save_app(ctx: Admin, session: DB, deps: Deps, platform: str, data: OfficialAppIn) -> OfficialAppOut:
    return service.save_app(session, ctx, platform, data, deps.box)


@router.delete(
    "/channels/apps/{platform}", operation_id="deleteOfficialApp", status_code=status.HTTP_204_NO_CONTENT
)
def delete_app(ctx: Admin, session: DB, platform: str) -> Response:
    service.delete_app(session, ctx, platform)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/channels/settings", operation_id="getChannelSettings")
def get_settings(ctx: Viewer, session: DB) -> ChannelSettingsOut:
    return service.get_settings(session, ctx)


@router.put("/channels/settings", operation_id="saveChannelSettings")
def save_settings(ctx: Admin, session: DB, data: ChannelSettingsIn) -> ChannelSettingsOut:
    return service.save_settings(session, ctx, data)


@router.get("/channels/connections", operation_id="listConnections")
def list_connections(ctx: Viewer, session: DB) -> list[ConnectionOut]:
    return service.list_connections(session, ctx)


@router.post("/accounts/{account_id}/connect", operation_id="startConnect")
def start_connect(
    ctx: Operator, session: DB, deps: Deps, request: Request, account_id: uuid.UUID
) -> ConnectStart:
    """Authorize the account on its platform: open ``url``; the platform comes back to the callback."""
    origin = str(request.base_url).rstrip("/")
    return service.start_connect(session, ctx, account_id, origin, deps)


@router.post("/accounts/{account_id}/connect/password", operation_id="connectWithPassword")
def connect_password(
    ctx: Operator, session: DB, deps: Deps, account_id: uuid.UUID, data: PasswordConnectIn
) -> ConnectionOut:
    """Connect with an app password (Bluesky). The password is used once and not kept."""
    return service.connect_password(session, ctx, account_id, data, deps)


@router.put("/accounts/{account_id}/connection/target", operation_id="chooseConnectionTarget")
def choose_target(ctx: Operator, session: DB, account_id: uuid.UUID, data: TargetIn) -> ConnectionOut:
    return service.choose_target(session, ctx, account_id, data)


@router.delete(
    "/accounts/{account_id}/connection",
    operation_id="disconnectAccount",
    status_code=status.HTTP_204_NO_CONTENT,
)
def disconnect(ctx: Operator, session: DB, account_id: uuid.UUID) -> Response:
    service.disconnect(session, ctx, account_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@public.get("/callback", include_in_schema=False)
def callback(
    session: DB,
    deps: Deps,
    user: OptionalUser,
    state: str = "",
    code: str | None = None,
    error: str | None = None,
    error_description: str | None = None,
) -> RedirectResponse:
    """Where platforms send the member back after authorizing. Always ends on the accounts page."""
    if user is None:
        return RedirectResponse(
            f"/?connect_error={quote('请先登录 ThingPrism，再重新授权')}", status_code=303
        )
    done = service.finish_connect(session, user, state, code, error_description or error, deps)
    if done.workspace_id is None:
        return RedirectResponse(f"/?connect_error={quote(done.error or '')}", status_code=303)
    page = f"/w/{done.workspace_id}/accounts"
    if done.error:
        return RedirectResponse(f"{page}?connect_error={quote(done.error)}", status_code=303)
    return RedirectResponse(f"{page}?connected={done.account_id}", status_code=303)


@public.get("/media/{token}", include_in_schema=False)
def media(deps: Deps, token: str) -> FileResponse:
    """A picture a platform downloads while publishing (Instagram, Threads, TikTok). The signed,
    expiring link is the permission."""
    path, media_type = service.media_file(token, deps.box, deps.store)
    return FileResponse(path, media_type=media_type, headers={"Cache-Control": "private, max-age=3600"})

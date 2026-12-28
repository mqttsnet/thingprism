"""``/web-views``: the official pages of accounts, for the page 对话."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, status

from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES
from thingprism.modules.workspace.schemas import Feature
from thingprism.modules.workspace.service import WorkspaceContext, require_permission, requires_feature

from . import leaving as leaving  # hears when a member goes
from . import service
from .schemas import WebViewOpen, WebViewOut, WebViewZoom

router = APIRouter(
    prefix="/api/workspaces/{workspace_id}/web-views",
    tags=["web-views"],
    responses=ERROR_RESPONSES,
    dependencies=[Depends(requires_feature(Feature.ACCOUNTS))],
)
User = Annotated[WorkspaceContext, Depends(require_permission("instances.use"))]


@router.get("", operation_id="listWebViews")
def list_web_views(ctx: User, session: DB) -> list[WebViewOut]:
    """The member's own pages, the one shown last first."""
    return service.listing(session, ctx)


@router.post("", operation_id="openWebView")
def open_web_view(data: WebViewOpen, ctx: User, session: DB, request: Request) -> WebViewOut:
    """Open it, or bring it to the front. ``opening`` becomes ``open`` when the computer has answered."""
    return service.show(session, ctx, request.app.state.secret_box, data)


@router.delete("/{view_id}", operation_id="closeWebView", status_code=status.HTTP_204_NO_CONTENT)
def close_web_view(view_id: uuid.UUID, ctx: User, session: DB) -> None:
    service.close(session, ctx, view_id)


@router.put("/{view_id}/zoom", operation_id="zoomWebView")
def zoom_web_view(view_id: uuid.UUID, data: WebViewZoom, ctx: User, session: DB) -> WebViewOut:
    return service.set_zoom(session, ctx, view_id, data.percent)


@router.post("/{view_id}/signed-in", operation_id="confirmWebViewSignIn")
def confirm_sign_in(view_id: uuid.UUID, ctx: User, session: DB) -> WebViewOut:
    """The user says that they have signed in, where that cannot be seen (``applies.signed_in``)."""
    return service.confirm(session, ctx, view_id)

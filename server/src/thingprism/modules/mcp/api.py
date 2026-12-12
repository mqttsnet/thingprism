import uuid
from typing import Annotated, Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Body, Depends, Header, Request, status
from fastapi.responses import JSONResponse, Response

from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES, Forbidden
from thingprism.modules.workspace.schemas import Feature, Role
from thingprism.modules.workspace.service import WorkspaceContext, require_role, requires_feature

from . import service
from .schemas import McpInfo, TokenCreate, TokenCreated, TokenOut

router = APIRouter(
    dependencies=[Depends(requires_feature(Feature.AI))],
    prefix="/api/workspaces/{workspace_id}",
    tags=["mcp"],
    responses=ERROR_RESPONSES,
)
Viewer = Annotated[WorkspaceContext, Depends(require_role(Role.VIEWER))]
# The MCP endpoint itself authenticates with a personal access token, not the session cookie, so it
# lives on its own router; ``service.authenticate`` refuses workspaces without the AI feature.
protocol = APIRouter(prefix="/api/workspaces/{workspace_id}", tags=["mcp"], responses=ERROR_RESPONSES)


@router.get("/mcp/info", operation_id="getMcpInfo")
def get_info(ctx: Viewer) -> McpInfo:
    return service.info(ctx)


@router.get("/mcp/tokens", operation_id="listAccessTokens")
def list_tokens(ctx: Viewer, session: DB) -> list[TokenOut]:
    return service.list_tokens(session, ctx)


@router.post("/mcp/tokens", operation_id="createAccessToken", status_code=status.HTTP_201_CREATED)
def create_token(ctx: Viewer, session: DB, data: TokenCreate) -> TokenCreated:
    """The token is shown once. It acts as you, with your role, up to the access chosen here."""
    return service.create_token(session, ctx, data)


@router.post("/mcp/tokens/{token_id}/revoke", operation_id="revokeAccessToken")
def revoke_token(ctx: Viewer, session: DB, token_id: uuid.UUID) -> TokenOut:
    return service.revoke_token(session, ctx, token_id)


def _same_origin(request: Request, origin: str | None) -> bool:
    """Browsers send ``Origin``; a page on another site must not drive the endpoint (DNS rebinding)."""
    if not origin or origin == "null":
        return origin is None
    return urlsplit(origin).netloc == request.headers.get("host", "")


@protocol.post("/mcp", include_in_schema=False)
def mcp(
    request: Request,
    workspace_id: uuid.UUID,
    session: DB,
    payload: Annotated[Any, Body()],
    authorization: Annotated[str | None, Header()] = None,
    origin: Annotated[str | None, Header()] = None,
) -> Response:
    """MCP over streamable HTTP: one JSON-RPC message (or batch) in, one JSON response out."""
    if not _same_origin(request, origin):
        raise Forbidden("不接受来自其他网站的请求", code="origin_refused")
    caller = service.authenticate(session, workspace_id, authorization)
    state = request.app.state
    deps = service.Deps(
        box=state.secret_box,
        outbound=state.outbound,
        embedded=bool(state.settings.embedded_runner),
        site=(state.settings.public_url or str(request.base_url)).rstrip("/"),
    )
    answer = service.handle(session, caller, payload, deps)
    if answer is None:
        return Response(status_code=status.HTTP_202_ACCEPTED)
    return JSONResponse(answer)

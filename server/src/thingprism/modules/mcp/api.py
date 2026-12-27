import json
import uuid
from typing import Annotated, Any
from urllib.parse import urlsplit

import anyio.to_thread
from fastapi import APIRouter, Body, Depends, Header, Request, status
from fastapi.responses import JSONResponse, Response

from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES, AppError, Forbidden
from thingprism.modules.gateway import service as gateway
from thingprism.modules.gateway.service import Refused, key_of
from thingprism.modules.workspace.schemas import Feature, Role
from thingprism.modules.workspace.service import WorkspaceContext, require_role, requires_feature

from . import service
from .callers import of_app, placed
from .rpc import Conversation
from .schemas import McpInfo, TokenCreate, TokenCreated, TokenOut

router = APIRouter(
    dependencies=[Depends(requires_feature(Feature.GATEWAY))],
    prefix="/api/workspaces/{workspace_id}",
    tags=["mcp"],
    responses=ERROR_RESPONSES,
)
Viewer = Annotated[WorkspaceContext, Depends(require_role(Role.VIEWER))]
# The MCP endpoint itself authenticates with a personal access token, not the session cookie, so it
# lives on its own router; ``service.authenticate`` refuses workspaces without the gateway feature.
protocol = APIRouter(prefix="/api/workspaces/{workspace_id}", tags=["mcp"], responses=ERROR_RESPONSES)
door = APIRouter(tags=["mcp"])
"""At the root and in the gateway's door for the network. It asks for a key itself."""

MAX_BODY = 4 * 1024 * 1024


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


def _respond(answer: Any) -> Response:
    if answer is None:
        return Response(status_code=status.HTTP_202_ACCEPTED)
    return JSONResponse(answer)


@protocol.post("/mcp", include_in_schema=False)
def mcp(
    request: Request,
    workspace_id: uuid.UUID,
    session: DB,
    payload: Annotated[Any, Body()],
    authorization: Annotated[str | None, Header()] = None,
    origin: Annotated[str | None, Header()] = None,
) -> Response:
    """MCP for a member's own programs, with a personal access token."""
    if not _same_origin(request, origin):
        raise Forbidden("不接受来自其他网站的请求", code="origin_refused")
    caller = placed(service.authenticate(session, workspace_id, authorization), _ip(request))
    return _respond(Conversation(session, caller, request.app.state.public_mcp).answer(payload))


# ------------------------------------------------------------------ beside /v1, where the key decides


@door.post("/mcp", include_in_schema=False)
async def door_mcp(request: Request) -> Response:
    """The same at the gateway's address, for an application's key or a personal access token. It obeys
    the gateway's switch and its setting of where requests may come from."""
    if not _same_origin(request, request.headers.get("origin")):
        return _refuse(403, "origin_refused", "不接受来自其他网站的请求")
    key, ip = key_of(request), _ip(request)
    if wait := request.app.state.gateway.wrong_keys.wait(ip or "?"):
        return _refuse(429, "too_many_requests", "试的次数太多了，请稍后再试", wait)
    try:
        app = await request.app.state.gateway.caller(key, ip) if key.startswith(gateway.PREFIX) else None
        payload = await _payload(request)
    except Refused as exc:
        return _refuse(exc.status, exc.reason.code, exc.reason.text, exc.retry_after)
    if payload is None:
        return _refuse(400, "bad_request", "请求的内容不是 JSON，或者太大")

    def work() -> Response:
        # Not ``begin()``: what is done so far is committed before other servers are asked, which may
        # take a while, and the next question goes on in the same session.
        with request.app.state.session_factory() as session:
            if app is not None:
                caller = of_app(session, app, ip)
            else:
                caller = placed(service.authenticate(session, None, f"Bearer {key}"), ip)
                gateway.check_place(session, caller.ctx.workspace_id, ip)
            answer = Conversation(session, caller, request.app.state.public_mcp).answer(payload)
            session.commit()
            return _respond(answer)

    try:
        return await anyio.to_thread.run_sync(work)
    except Refused as exc:
        return _refuse(exc.status, exc.reason.code, exc.reason.text, exc.retry_after)
    except AppError as exc:
        if exc.status == 401:
            request.app.state.gateway.wrong_keys.hit(ip or "?")
        return _refuse(exc.status, exc.code, exc.message)


@door.get("/mcp", include_in_schema=False)
@door.delete("/mcp", include_in_schema=False)
def door_other() -> Response:
    """Clients ask whether there is a stream to listen to, or a session to end. There is neither."""
    return Response(status_code=status.HTTP_405_METHOD_NOT_ALLOWED, headers={"Allow": "POST"})


def _ip(request: Request) -> str | None:
    return request.client.host if request.client else None


async def _payload(request: Request) -> Any:
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_BODY:
            return None
    try:
        return json.loads(data)
    except ValueError:
        return None


def _refuse(status_code: int, code: str, message: str, retry_after: int | None = None) -> JSONResponse:
    headers = {"WWW-Authenticate": "Bearer"} if status_code == 401 else {}
    if retry_after is not None:
        headers["Retry-After"] = str(retry_after)
    return JSONResponse({"error": {"code": code, "message": message}}, status_code, headers)

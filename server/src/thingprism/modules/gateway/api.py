"""Two routers: managing the gateway (signed-in members), and what applications call with a key."""

import json
import uuid
from datetime import datetime
from typing import Annotated, Any

import anyio.to_thread
from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import JSONResponse, Response, StreamingResponse
from sqlalchemy.orm import Session

from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES
from thingprism.integrations.llm import Protocol
from thingprism.integrations.llm.exchange import CODECS
from thingprism.modules.pools import service as pools
from thingprism.modules.workspace.schemas import Feature
from thingprism.modules.workspace.service import WorkspaceContext, require_permission, requires_feature

from . import apps, catalog, records, service
from .apps import Caller, Refused
from .listener import GatewayListener
from .schemas import (
    GatewayAliasIn,
    GatewayAppCreated,
    GatewayAppIn,
    GatewayAppOut,
    GatewayAppUpdate,
    GatewayModelOut,
    GatewayModelUpdate,
    GatewayOut,
    GatewayRequestOut,
    GatewaySettingsIn,
)
from .serving import Gateway
from .worker import ModelLists

router = APIRouter(
    prefix="/api/workspaces/{workspace_id}/gateway",
    tags=["gateway"],
    responses=ERROR_RESPONSES,
    dependencies=[Depends(requires_feature(Feature.GATEWAY))],
)
Reader = Annotated[WorkspaceContext, Depends(require_permission("gateway.read"))]
Manager = Annotated[WorkspaceContext, Depends(require_permission("gateway.manage"))]


def _listener(request: Request) -> GatewayListener:
    return request.app.state.gateway_listener


def _lists(request: Request) -> ModelLists:
    return request.app.state.gateway_models


Listener = Annotated[GatewayListener, Depends(_listener)]
Lists = Annotated[ModelLists, Depends(_lists)]


@router.get("", operation_id="getGateway")
def get_gateway(ctx: Reader, session: DB, request: Request, listener: Listener) -> GatewayOut:
    return service.read_settings(session, ctx, request.app.state.settings, listener)


@router.put("", operation_id="saveGateway")
def save_gateway(
    data: GatewaySettingsIn, ctx: Manager, session: DB, request: Request, listener: Listener
) -> GatewayOut:
    service.save_settings(session, ctx, data)
    session.commit()  # the listener looks at all workspaces
    listener.adjust(session)
    return service.read_settings(session, ctx, request.app.state.settings, listener)


# ------------------------------------------------------------------ applications


@router.get("/apps", operation_id="listGatewayApps")
def list_apps(ctx: Reader, session: DB) -> list[GatewayAppOut]:
    return apps.list_apps(session, ctx)


@router.post("/apps", status_code=status.HTTP_201_CREATED, operation_id="createGatewayApp")
def create_app(data: GatewayAppIn, ctx: Manager, session: DB, lists: Lists) -> GatewayAppCreated:
    """The answer has the application's key, which is not shown again."""
    lists.refresh_soon(ctx.workspace_id)
    return apps.create(session, ctx, data)


@router.patch("/apps/{app_id}", operation_id="updateGatewayApp")
def update_app(app_id: uuid.UUID, data: GatewayAppUpdate, ctx: Manager, session: DB) -> GatewayAppOut:
    return apps.update(session, ctx, app_id, data)


@router.post("/apps/{app_id}/rotate", operation_id="rotateGatewayKey")
def rotate_key(app_id: uuid.UUID, ctx: Manager, session: DB) -> GatewayAppCreated:
    """A new key. The old one stops working at once."""
    return apps.rotate(session, ctx, app_id)


@router.delete("/apps/{app_id}", status_code=status.HTTP_204_NO_CONTENT, operation_id="deleteGatewayApp")
def delete_app(app_id: uuid.UUID, ctx: Manager, session: DB) -> None:
    """Disconnect it at once. It can be restored for ten minutes."""
    apps.revoke(session, ctx, app_id)


@router.post("/apps/{app_id}/restore", operation_id="restoreGatewayApp")
def restore_app(app_id: uuid.UUID, ctx: Manager, session: DB) -> GatewayAppOut:
    return apps.restore(session, ctx, app_id)


# ------------------------------------------------------------------ models and requests


@router.get("/models", operation_id="listGatewayModels")
def list_models(ctx: Reader, session: DB, lists: Lists) -> list[GatewayModelOut]:
    """Every model the API keys offer, aliases first. Lists that are old are read again meanwhile."""
    lists.refresh_soon(ctx.workspace_id)
    return catalog.list_models(session, ctx.workspace_id)


@router.patch("/models/{name:path}", operation_id="updateGatewayModel")
def update_model(name: str, data: GatewayModelUpdate, ctx: Manager, session: DB) -> GatewayModelOut:
    return catalog.update(session, ctx, name, data)


@router.post("/aliases", status_code=status.HTTP_201_CREATED, operation_id="createGatewayAlias")
def create_alias(data: GatewayAliasIn, ctx: Manager, session: DB) -> GatewayModelOut:
    return catalog.add_alias(session, ctx, data)


@router.delete(
    "/aliases/{name:path}", status_code=status.HTTP_204_NO_CONTENT, operation_id="deleteGatewayAlias"
)
def delete_alias(name: str, ctx: Manager, session: DB) -> None:
    catalog.remove_alias(session, ctx, name)


@router.get("/requests", operation_id="listGatewayRequests")
def list_requests(
    ctx: Reader,
    session: DB,
    before: datetime | None = None,
    app_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[GatewayRequestOut]:
    """The latest requests, newest first. What was asked and answered is not kept."""
    return records.list_requests(session, ctx, before=before, limit=limit, app_id=app_id)


# ------------------------------------------------------------------ what applications call

protocol = APIRouter(tags=["gateway"], include_in_schema=False)
MAX_BODY = 64 * 1024 * 1024


def key_of(request: Request) -> str:
    """The key, where each kind of client puts it."""
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer" and token:
        return token.strip()
    return request.headers.get("x-api-key", "").strip()


def _refused(refused: Refused, speaks: Protocol) -> JSONResponse:
    body = CODECS[speaks].write_error(refused.status, refused.reason.text, refused.reason.code)
    headers = {"Retry-After": str(refused.retry_after)} if refused.retry_after else None
    return JSONResponse(body, status_code=refused.status, headers=headers)


async def _body(request: Request) -> dict[str, Any] | None:
    raw = b""
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > MAX_BODY:
            return None
    try:
        body = json.loads(raw)
    except ValueError:
        return None
    return body if isinstance(body, dict) else None


async def _answer(request: Request, speaks: Protocol) -> Response:
    gateway: Gateway = request.app.state.gateway
    try:
        caller = await gateway.caller(key_of(request), request.client.host if request.client else None)
    except Refused as exc:
        return _refused(exc, speaks)
    body = await _body(request)
    if body is None:
        error = CODECS[speaks].write_error(
            400, "The request body has to be a JSON object.", "invalid_request"
        )
        return JSONResponse(error, status_code=400)
    reply = await gateway.answer(caller, speaks, body, request.headers)
    headers = {"Retry-After": str(reply.retry_after)} if reply.retry_after else {}
    if reply.chunks is None:
        return JSONResponse(reply.body, status_code=reply.status, headers=headers)
    return StreamingResponse(
        reply.chunks,
        media_type="text/event-stream",
        # Proxies in between must neither keep nor collect it.
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@protocol.post("/v1/chat/completions")
async def chat_completions(request: Request) -> Response:
    """OpenAI Chat Completions."""
    return await _answer(request, "chat")


@protocol.post("/v1/responses")
async def responses(request: Request) -> Response:
    """OpenAI Responses, for Codex."""
    return await _answer(request, "responses")


@protocol.post("/v1/messages")
async def messages(request: Request) -> Response:
    """Anthropic Messages, for Claude Code."""
    return await _answer(request, "messages")


@protocol.get("/v1/models")
async def models(request: Request) -> Response:
    """What this application may ask for, in a form that OpenAI's and Anthropic's clients both read."""
    gateway: Gateway = request.app.state.gateway
    speaks: Protocol = "messages" if "anthropic-version" in request.headers else "chat"
    try:
        caller = await gateway.caller(key_of(request), request.client.host if request.client else None)
    except Refused as exc:
        return _refused(exc, speaks)

    def look() -> list[str]:
        with request.app.state.session_factory() as session:
            return _names(session, caller)

    names = await anyio.to_thread.run_sync(look)
    data = [
        {
            "id": name,
            "object": "model",
            "type": "model",
            "display_name": name,
            "created": 0,
            "created_at": "1970-01-01T00:00:00Z",
            "owned_by": "thingprism",
        }
        for name in names
    ]
    ends = {"first_id": names[0] if names else None, "last_id": names[-1] if names else None}
    return JSONResponse({"object": "list", "data": data, "has_more": False, **ends})


def _names(session: Session, caller: Caller) -> list[str]:
    members = None
    if caller.pool_id is not None:
        rows = pools.member_rows(session, [caller.pool_id]).get(caller.pool_id, [])
        members = {row.account_id for row in rows}
    return catalog.names_for(session, caller.workspace_id, caller.models, members)

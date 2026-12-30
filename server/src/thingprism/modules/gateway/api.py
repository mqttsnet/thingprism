"""Two routers: managing the gateway (signed-in members), and what applications call with a key."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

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
from .apps import key_of
from .callers import Caller, Refused
from .listener import GatewayListener
from .origin import came_from
from .reading import read_json
from .schemas import (
    GatewayAliasIn,
    GatewayAppCreated,
    GatewayAppIn,
    GatewayAppOut,
    GatewayAppUpdate,
    GatewayCatalogRefreshOut,
    GatewayModelOut,
    GatewayModelTestIn,
    GatewayModelTestOut,
    GatewayModelUpdate,
    GatewayOut,
    GatewayRequestOriginFilter,
    GatewayRequestOut,
    GatewayRequestStats,
    GatewayRequestStatusFilter,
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
Connector = Annotated[WorkspaceContext, Depends(require_permission("gateway.connect"))]
"""Members have only the applications they have connected themselves; admins have all."""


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
def create_app(data: GatewayAppIn, ctx: Connector, session: DB, lists: Lists) -> GatewayAppCreated:
    """The answer has the application's key, which is not shown again."""
    lists.refresh_soon(ctx.workspace_id)
    return apps.create(session, ctx, data)


@router.patch("/apps/{app_id}", operation_id="updateGatewayApp")
def update_app(app_id: uuid.UUID, data: GatewayAppUpdate, ctx: Connector, session: DB) -> GatewayAppOut:
    return apps.update(session, ctx, app_id, data)


@router.post("/apps/{app_id}/rotate", operation_id="rotateGatewayKey")
def rotate_key(app_id: uuid.UUID, ctx: Connector, session: DB) -> GatewayAppCreated:
    """A new key. The old one stops working at once."""
    return apps.rotate(session, ctx, app_id)


@router.delete("/apps/{app_id}", status_code=status.HTTP_204_NO_CONTENT, operation_id="deleteGatewayApp")
def delete_app(app_id: uuid.UUID, ctx: Connector, session: DB) -> None:
    """Disconnect it at once. It can be restored for ten minutes."""
    apps.revoke(session, ctx, app_id)


@router.post("/apps/{app_id}/restore", operation_id="restoreGatewayApp")
def restore_app(app_id: uuid.UUID, ctx: Connector, session: DB) -> GatewayAppOut:
    return apps.restore(session, ctx, app_id)


# ------------------------------------------------------------------ models and requests


@router.get("/models", operation_id="listGatewayModels")
def list_models(ctx: Reader, session: DB, lists: Lists) -> list[GatewayModelOut]:
    """Every model the API keys offer, aliases first. Lists that are old are read again meanwhile."""
    lists.refresh_soon(ctx.workspace_id)
    return catalog.list_models(session, ctx.workspace_id)


@router.post("/models/refresh", operation_id="refreshGatewayModels")
def refresh_models(ctx: Manager, session: DB, lists: Lists) -> GatewayCatalogRefreshOut:
    """Refresh vendor model catalogs for every API key account in this workspace immediately."""
    count = lists.refresh_now(ctx.workspace_id)
    models = catalog.list_models(session, ctx.workspace_id)
    return GatewayCatalogRefreshOut(accounts=count, models=len(models))


@router.post("/models/test", operation_id="testGatewayModel")
async def test_model(data: GatewayModelTestIn, ctx: Manager, request: Request) -> GatewayModelTestOut:
    """Run a minimal live connectivity and latency probe for a gateway model."""
    gateway: Gateway = request.app.state.gateway
    return await gateway.probe(ctx.workspace_id, data.model, data.account_id)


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
    status_filter: Annotated[GatewayRequestStatusFilter, Query(alias="status")] = "all",
    model: Annotated[str | None, Query(max_length=200)] = None,
    origin: GatewayRequestOriginFilter = "all",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[GatewayRequestOut]:
    """The latest requests, newest first. What was asked and answered is not kept."""
    return records.list_requests(
        session,
        ctx,
        before=before,
        limit=limit,
        app_id=app_id,
        status_filter=status_filter,
        model=model,
        origin=origin,
    )


@router.get("/requests/stats", operation_id="getGatewayRequestStats")
def request_stats(
    ctx: Reader,
    session: DB,
    hours: Literal["1", "24", "168"] = "24",
    app_id: uuid.UUID | None = None,
) -> GatewayRequestStats:
    """Success rate (excluding client cancels), fallbacks, TTFT and P95 latency over the chosen window."""
    return records.stats(session, ctx, hours=int(hours), app_id=app_id)


@router.get(
    "/requests/export",
    operation_id="exportGatewayRequests",
    response_class=Response,
    responses={200: {"content": {"text/csv": {}}, "description": "Filtered request metadata as CSV"}},
)
def export_requests(
    ctx: Reader,
    session: DB,
    app_id: uuid.UUID | None = None,
    status_filter: Annotated[GatewayRequestStatusFilter, Query(alias="status")] = "all",
    model: Annotated[str | None, Query(max_length=200)] = None,
    origin: GatewayRequestOriginFilter = "all",
    limit: Annotated[int, Query(ge=1, le=5000)] = 2000,
) -> Response:
    """Export filtered gateway request metadata as CSV (never conversation contents)."""
    return Response(
        records.export_csv(
            session,
            ctx,
            app_id=app_id,
            status_filter=status_filter,
            model=model,
            origin=origin,
            limit=limit,
        ),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="thingprism-gateway-requests.csv"',
            "Cache-Control": "no-store",
        },
    )


# ------------------------------------------------------------------ what applications call

protocol = APIRouter(tags=["gateway"], include_in_schema=False)


def _refused(refused: Refused, speaks: Protocol) -> JSONResponse:
    body = CODECS[speaks].write_error(refused.status, refused.reason.text, refused.reason.code)
    headers = {"Retry-After": str(refused.retry_after)} if refused.retry_after else None
    return JSONResponse(body, status_code=refused.status, headers=headers)


async def _answer(request: Request, speaks: Protocol) -> Response:
    gateway: Gateway = request.app.state.gateway
    try:
        caller = await gateway.caller(key_of(request), came_from(request))
    except Refused as exc:
        return _refused(exc, speaks)
    body = await read_json(request)
    if not isinstance(body, dict):
        error = CODECS[speaks].write_error(
            400, "The request body has to be a JSON object.", "invalid_request"
        )
        return JSONResponse(error, status_code=400)
    reply = await gateway.answer(caller, speaks, body, request.headers)
    headers = {**reply.headers, **({"Retry-After": str(reply.retry_after)} if reply.retry_after else {})}
    if reply.chunks is None:
        return JSONResponse(reply.body, status_code=reply.status, headers=headers)
    return StreamingResponse(
        reply.chunks,
        media_type="text/event-stream",
        # Proxies in between must neither keep nor collect it.
        headers={**headers, "Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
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


async def _answer_json_endpoint(request: Request, path: str) -> Response:
    gateway: Gateway = request.app.state.gateway
    try:
        caller = await gateway.caller(key_of(request), came_from(request))
    except Refused as exc:
        return _refused(exc, "chat")
    body = await read_json(request)
    if not isinstance(body, dict):
        error = CODECS["chat"].write_error(
            400, "The request body has to be a JSON object.", "invalid_request"
        )
        return JSONResponse(error, status_code=400)
    model = str(body.get("model") or "")
    reply = await gateway.answer_endpoint(caller, path, model, json_body=body, headers=request.headers)
    headers = {**reply.headers, **({"Retry-After": str(reply.retry_after)} if reply.retry_after else {})}
    if reply.raw is not None:
        return Response(
            content=reply.raw,
            status_code=reply.status,
            media_type=reply.media_type or "application/json",
            headers=headers,
        )
    return JSONResponse(reply.body, status_code=reply.status, headers=headers)


@protocol.post("/v1/embeddings")
async def embeddings(request: Request) -> Response:
    """OpenAI Embeddings, for knowledge bases and vector search."""
    return await _answer_json_endpoint(request, "/embeddings")


@protocol.post("/v1/images/generations")
async def images_generations(request: Request) -> Response:
    """OpenAI Images Generations."""
    return await _answer_json_endpoint(request, "/images/generations")


@protocol.post("/v1/audio/speech")
async def audio_speech(request: Request) -> Response:
    """OpenAI Text-to-Speech."""
    return await _answer_json_endpoint(request, "/audio/speech")


@protocol.post("/v1/audio/transcriptions")
async def audio_transcriptions(request: Request) -> Response:
    """OpenAI Speech-to-Text (multipart/form-data)."""
    gateway: Gateway = request.app.state.gateway
    try:
        caller = await gateway.caller(key_of(request), came_from(request))
    except Refused as exc:
        return _refused(exc, "chat")
    raw = await request.body()
    content_type = request.headers.get("content-type") or ""
    model = _multipart_field(raw, "model")
    reply = await gateway.answer_endpoint(
        caller,
        "/audio/transcriptions",
        model,
        raw_body=raw,
        content_type=content_type,
        headers=request.headers,
    )
    headers = {**reply.headers, **({"Retry-After": str(reply.retry_after)} if reply.retry_after else {})}
    if reply.raw is not None:
        return Response(
            content=reply.raw,
            status_code=reply.status,
            media_type=reply.media_type or "application/json",
            headers=headers,
        )
    return JSONResponse(reply.body, status_code=reply.status, headers=headers)


def _multipart_field(raw: bytes, name: str) -> str:
    """Extract a short text field such as ``model`` from a multipart/form-data body without repacking it."""
    needle = f'name="{name}"'.encode()
    pos = raw.find(needle)
    if pos < 0:
        return ""
    sep = raw.find(b"\r\n\r\n", pos)
    if sep < 0:
        sep = raw.find(b"\n\n", pos)
        start = sep + 2
    else:
        start = sep + 4
    if sep < 0:
        return ""
    end = raw.find(b"\r\n--", start)
    if end < 0:
        end = raw.find(b"\n--", start)
    value = raw[start:end] if end >= 0 else raw[start : start + 200]
    return value.strip().decode("utf-8", errors="ignore")[:200]


@protocol.get("/v1/models")
async def models(request: Request) -> Response:
    """What this application may ask for, in a form that OpenAI's and Anthropic's clients both read."""
    gateway: Gateway = request.app.state.gateway
    speaks: Protocol = "messages" if "anthropic-version" in request.headers else "chat"
    try:
        caller = await gateway.caller(key_of(request), came_from(request))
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

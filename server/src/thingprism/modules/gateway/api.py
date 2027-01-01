"""Two routers: managing the gateway (signed-in members), and what applications call with a key."""

import asyncio
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from datetime import datetime
from types import MappingProxyType
from typing import Annotated, Any, Literal

import anyio.to_thread
from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import JSONResponse, Response, StreamingResponse
from sqlalchemy.orm import Session

from thingprism.core.db import DB, only_waiting
from thingprism.core.errors import ERROR_RESPONSES
from thingprism.integrations.llm import Kind, Protocol
from thingprism.integrations.llm.exchange import CODECS
from thingprism.integrations.llm.sse import dumps
from thingprism.modules.pools import service as pools
from thingprism.modules.workspace.schemas import Feature
from thingprism.modules.workspace.service import WorkspaceContext, require_permission, requires_feature

from . import apps, catalog, records, service, unsaved
from .apps import key_in_address, key_of
from .callers import Caller, Refused
from .listener import GatewayListener
from .origin import came_from
from .reading import read_a_form, read_json
from .reasons import reason
from .schemas import (
    GatewayAliasIn,
    GatewayAppCreated,
    GatewayAppIn,
    GatewayAppOut,
    GatewayAppUpdate,
    GatewayCatalogRefreshOut,
    GatewayModelOut,
    GatewayModelUpdate,
    GatewayOut,
    GatewayRequestOriginFilter,
    GatewayRequestOut,
    GatewayRequestStats,
    GatewayRequestStatusFilter,
    GatewaySettingsIn,
    GatewayTestIn,
    GatewayTestOut,
    GatewayTestStep,
    UnsavedKeyIn,
    UnsavedKeyOut,
    UnsavedKeyTestIn,
)
from .serving import Gateway, Reply
from .worker import ModelLists

Answers = Callable[[int], Awaitable[None]]

router = APIRouter(
    prefix="/api/workspaces/{workspace_id}/gateway",
    tags=["gateway"],
    responses=ERROR_RESPONSES,
    dependencies=[Depends(requires_feature(Feature.GATEWAY))],
)
keys = APIRouter(
    prefix="/api/workspaces/{workspace_id}/unsaved-keys",
    tags=["accounts"],
    responses=ERROR_RESPONSES,
    dependencies=[Depends(requires_feature(Feature.ACCOUNTS))],
)
"""For whoever adds API keys, which are accounts."""
KeyKeeper = Annotated[WorkspaceContext, Depends(require_permission("accounts.manage"))]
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
    """Every model the API keys offer, aliases first and those that hold no conversation (``makes``) last.
    Lists that are old are read again meanwhile."""
    lists.refresh_soon(ctx.workspace_id)
    return catalog.list_models(session, ctx.workspace_id)


@router.post("/models/refresh", operation_id="refreshGatewayModels")
def refresh_models(ctx: Manager, session: DB, lists: Lists) -> GatewayCatalogRefreshOut:
    """Refresh vendor model catalogs for every API key account in this workspace immediately."""
    session.commit()
    with only_waiting(session):  # for the vendors
        count = lists.refresh_now(ctx.workspace_id)
    models = catalog.for_talking(session, ctx.workspace_id)
    return GatewayCatalogRefreshOut(accounts=count, models=len(models))


@router.post("/models/test", operation_id="testGatewayModel")
async def test_model(data: GatewayTestIn, ctx: Manager, request: Request) -> GatewayTestOut:
    """Try a key or a model: whether it answers and can use tools, and if not, what is wrong and what helps.
    It asks the model something, which takes a few tokens."""
    gateway: Gateway = request.app.state.gateway
    return await gateway.try_out(ctx.workspace_id, data.model, data.account_id, by=ctx.user.id)


@router.post("/models/test/steps", operation_id="followGatewayModelTest", response_model=GatewayTestStep)
async def follow_model_test(data: GatewayTestIn, ctx: Manager, request: Request) -> Any:
    """The same, told line by line (``application/x-ndjson``) while somebody is waiting: the result comes
    last."""
    gateway: Gateway = request.app.state.gateway

    def ask(answers: Answers) -> Awaitable[GatewayTestOut]:
        return gateway.try_out(ctx.workspace_id, data.model, data.account_id, by=ctx.user.id, answers=answers)

    return StreamingResponse(_tested(ask), media_type="application/x-ndjson")


@keys.post("/models", operation_id="readUnsavedKey")
async def read_unsaved_key(data: UnsavedKeyIn, ctx: KeyKeeper, request: Request) -> UnsavedKeyOut:
    """Which models an API key has, before anybody adds it. Nothing is kept, and it costs nothing."""
    return await unsaved.read(request.app.state.gateway, ctx, data)


@keys.post("/test/steps", operation_id="followUnsavedKeyTest", response_model=GatewayTestStep)
async def follow_unsaved_key_test(data: UnsavedKeyTestIn, ctx: KeyKeeper, request: Request) -> Any:
    """Ask one of its models something, which takes a few tokens, and tell line by line what comes of it. The
    key is not added by that."""

    def ask(answers: Answers) -> Awaitable[GatewayTestOut]:
        return unsaved.test(request.app.state.gateway, ctx, data, data.model, answers)

    return StreamingResponse(_tested(ask), media_type="application/x-ndjson")


async def _tested(ask: Callable[[Answers], Awaitable[GatewayTestOut]]) -> AsyncIterator[str]:
    """Whoever closes the page ends it."""
    steps: asyncio.Queue[GatewayTestStep] = asyncio.Queue()

    async def answers(took: int) -> None:
        steps.put_nowait(GatewayTestStep(answers_after_ms=took))

    async def all_of_it() -> None:
        try:
            result = await ask(answers)
            steps.put_nowait(GatewayTestStep(result=result))
        except Exception:
            steps.put_nowait(GatewayTestStep())
            raise

    work = asyncio.create_task(all_of_it())
    try:
        while True:
            step = await steps.get()
            yield step.model_dump_json(exclude_none=step.result is None) + "\n"
            if step.answers_after_ms is None:
                break
        await work
    finally:
        work.cancel()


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
    tz: str | None = None,
) -> GatewayRequestStats:
    """Success rate (excluding client cancels), fallbacks, TTFT and P95 latency over the chosen window. With
    the reader's time zone also how many requests came in each hour of today."""
    return records.stats(session, ctx, hours=int(hours), app_id=app_id, tz=tz)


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


def _refused(refused: Refused, speaks: Protocol, more: Mapping[str, str] = MappingProxyType({})) -> Response:
    body = CODECS[speaks].write_error(refused.status, refused.reason.text, refused.reason.code)
    return _sent(Reply(refused.status, body, retry_after=refused.retry_after), more)


def _sent(reply: Reply, more: Mapping[str, str] = MappingProxyType({})) -> Response:
    headers = {**reply.headers, **more}
    if reply.retry_after:
        headers["Retry-After"] = str(reply.retry_after)
    if reply.chunks is not None:
        # Proxies in between must neither keep nor collect it.
        headers = {"Cache-Control": "no-cache", **headers, "X-Accel-Buffering": "no"}
        return StreamingResponse(reply.chunks, media_type="text/event-stream", headers=headers)
    if reply.raw is not None:
        kind = reply.media_type or "application/json"
        return Response(content=reply.raw, status_code=reply.status, media_type=kind, headers=headers)
    return JSONResponse(reply.body, status_code=reply.status, headers=headers)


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
    return _sent(await gateway.answer(caller, speaks, body, request.headers))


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


# Programs made for Gemini put the model into the address, and often the key as well. Whatever answers them
# is kept nowhere and tells no other site where it was.
_UNKEPT = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
_METHODS = frozenset({"generateContent", "streamGenerateContent", "countTokens"})


@protocol.post("/v1beta/models/{asked:path}")
async def generate_content(asked: str, request: Request) -> Response:
    """Google's ``generateContent``, for Gemini CLI."""
    gateway: Gateway = request.app.state.gateway
    key = key_in_address(request)
    try:
        caller = await gateway.caller(key, came_from(request))
    except Refused as exc:
        return _refused(exc, "generate", _UNKEPT)

    def wrong(status: int, message: str) -> JSONResponse:
        error = CODECS["generate"].write_error(status, message, "invalid_request")
        return JSONResponse(error, status_code=status, headers=_UNKEPT)

    model, _, method = asked.rpartition(":")
    if not model or method not in _METHODS:
        return wrong(404, f"There is no {method or asked} here, only {', '.join(sorted(_METHODS))}.")
    body = await read_json(request)
    if not isinstance(body, dict):
        return wrong(400, "The request body has to be a JSON object.")
    streamed = method == "streamGenerateContent"
    # Without ``alt=sse`` the pieces are wanted as one list. It is a list of one, when all of it is there.
    events = streamed and request.query_params.get("alt") == "sse"
    body |= {"model": model, "stream": events}
    if method == "countTokens":
        reply = await gateway.count(caller, body)
    else:
        reply = await gateway.answer(caller, "generate", body, request.headers)
    if streamed and not events and reply.status == 200:
        reply.body, reply.raw = None, dumps([reply.body]).encode()
    return _sent(reply, _UNKEPT)


async def _answer_endpoint(request: Request, path: str, *, form: bool = False) -> Response:
    gateway: Gateway = request.app.state.gateway
    try:
        caller = await gateway.caller(key_of(request), came_from(request))
    except Refused as exc:
        return _refused(exc, "chat")
    body = await (read_a_form(request) if form else read_json(request))
    if not isinstance(body, list if form else dict):
        wanted = "a multipart/form-data form" if form else "a JSON object"
        error = CODECS["chat"].write_error(
            400, f"The request body has to be {wanted}, of at most 64 MB.", "invalid_request"
        )
        return JSONResponse(error, status_code=400)
    return _sent(await gateway.answer_endpoint(caller, path, body, headers=request.headers))


@protocol.post("/v1/embeddings")
async def embeddings(request: Request) -> Response:
    """OpenAI Embeddings, for knowledge bases and vector search."""
    return await _answer_endpoint(request, "/embeddings")


@protocol.post("/v1/images/generations")
async def images_generations(request: Request) -> Response:
    """OpenAI Images Generations."""
    return await _answer_endpoint(request, "/images/generations")


@protocol.post("/v1/audio/speech")
async def audio_speech(request: Request) -> Response:
    """OpenAI Text-to-Speech."""
    return await _answer_endpoint(request, "/audio/speech")


@protocol.post("/v1/audio/transcriptions")
async def audio_transcriptions(request: Request) -> Response:
    """OpenAI Speech-to-Text (multipart/form-data)."""
    return await _answer_endpoint(request, "/audio/transcriptions", form=True)


@protocol.get("/v1/models")
async def models(request: Request) -> Response:
    """What this application may ask for, in a form that OpenAI's and Anthropic's clients both read. A program
    for conversations offers everything it finds here, so what makes something else is only named to who asks
    for it (``output_modalities``), as OpenRouter does."""
    asked = {word.strip() for word in request.query_params.get("output_modalities", "text").split(",")}
    return await _models(request, asked)


@protocol.get("/v1/embeddings/models")
async def embedding_models(request: Request) -> Response:
    return await _models(request, {"embeddings"})


@protocol.get("/v1/images/models")
async def image_models(request: Request) -> Response:
    return await _models(request, {"image"})


@protocol.get("/v1/audio/speech/models")
async def speech_models(request: Request) -> Response:
    return await _models(request, {"speech"})


@protocol.get("/v1/audio/transcriptions/models")
async def transcription_models(request: Request) -> Response:
    return await _models(request, {"transcription"})


async def _models(request: Request, asked: set[str]) -> Response:
    gateway: Gateway = request.app.state.gateway
    speaks: Protocol = "messages" if "anthropic-version" in request.headers else "chat"
    try:
        caller = await gateway.caller(key_of(request), came_from(request))
    except Refused as exc:
        return _refused(exc, speaks)

    found = await _names_for(request, caller)
    named = [(name, kind or "text") for name, kind in found if {"all", kind or "text"} & asked]
    data = [
        {
            "id": name,
            "object": "model",
            "type": "model",
            "display_name": name,
            "created": 0,
            "created_at": "1970-01-01T00:00:00Z",
            "owned_by": "thingprism",
            "architecture": {"output_modalities": [made]},
        }
        for name, made in named
    ]
    ends = {"first_id": data[0]["id"] if data else None, "last_id": data[-1]["id"] if data else None}
    return JSONResponse({"object": "list", "data": data, "has_more": False, **ends})


@protocol.get("/v1beta/models")
@protocol.get("/v1beta/models/{name:path}")
async def models_with_methods(request: Request, name: str = "") -> Response:
    """The same in Google's form, all of them or one."""
    gateway: Gateway = request.app.state.gateway
    key = key_in_address(request)
    try:
        caller = await gateway.caller(key, came_from(request))
    except Refused as exc:
        return _refused(exc, "generate", _UNKEPT)
    names = [one for one, makes in await _names_for(request, caller) if makes is None]
    if not name:
        return JSONResponse({"models": [_with_methods(one) for one in names]}, headers=_UNKEPT)
    if name in names:
        return JSONResponse(_with_methods(name), headers=_UNKEPT)
    return _refused(Refused(reason("gateway_model_unknown", model=name[:100]), 404), "generate", _UNKEPT)


def _with_methods(name: str) -> dict[str, Any]:
    """What is not known of a model, such as how much it reads or whether its vendor counts, is not said."""
    methods = ["generateContent"]
    return {"name": f"models/{name}", "displayName": name, "supportedGenerationMethods": methods}


async def _names_for(request: Request, caller: Caller) -> list[tuple[str, Kind | None]]:
    def look() -> list[tuple[str, Kind | None]]:
        with request.app.state.session_factory() as session:
            return _names(session, caller)

    return await anyio.to_thread.run_sync(look)


def _names(session: Session, caller: Caller) -> list[tuple[str, Kind | None]]:
    members = None
    if caller.pool_id is not None:
        rows = pools.member_rows(session, [caller.pool_id]).get(caller.pool_id, [])
        members = {row.account_id for row in rows}
    return catalog.names_for(session, caller.workspace_id, caller.models, members)

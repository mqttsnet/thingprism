"""``/instances`` and ``/conversations``: windows of official tools, and what was talked about earlier."""

import contextlib
import uuid
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import StreamingResponse

from thingprism.core import signed_in
from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES, AppError
from thingprism.core.signed_in import while_signed_in
from thingprism.modules.workspace.schemas import Feature
from thingprism.modules.workspace.service import WorkspaceContext, require_permission, requires_feature
from thingprism.runner.screens.wire import Size

from . import service
from .looking import Looking
from .schemas import (
    ConversationMoveOut,
    ConversationOut,
    InstanceCreate,
    InstanceOut,
    InstanceUpdate,
    KeepIn,
    MoveIn,
    ResumeIn,
    StoppedAll,
    SwitchIn,
)
from .screen_schemas import LastWords, ScreenEvent, ScreenInput, ScreenSize

router = APIRouter(
    prefix="/api/workspaces/{workspace_id}",
    tags=["instances"],
    responses=ERROR_RESPONSES,
    dependencies=[Depends(requires_feature(Feature.ACCOUNTS))],
)
Reader = Annotated[WorkspaceContext, Depends(require_permission("instances.read"))]
User = Annotated[WorkspaceContext, Depends(require_permission("instances.use"))]


@router.get("/instances", operation_id="listInstances")
def list_instances(ctx: Reader, session: DB) -> list[InstanceOut]:
    return service.windows.listing(session, ctx)


@router.post("/instances", operation_id="createInstance", status_code=status.HTTP_201_CREATED)
def create_instance(ctx: User, session: DB, data: InstanceCreate) -> InstanceOut:
    row = service.windows.create(session, ctx, data)
    if data.start:
        service.start(session, ctx, row.id)
    return service.windows.read(session, ctx, row.id)


@router.post("/instances/stop-all", operation_id="stopAllInstances")
def stop_all_instances(ctx: User, session: DB) -> StoppedAll:
    return StoppedAll(stopping=service.stop_all(session, ctx))


@router.get("/instances/{instance_id}", operation_id="getInstance")
def get_instance(ctx: Reader, session: DB, instance_id: uuid.UUID) -> InstanceOut:
    return service.windows.read(session, ctx, instance_id)


@router.patch("/instances/{instance_id}", operation_id="updateInstance")
def update_instance(ctx: User, session: DB, instance_id: uuid.UUID, data: InstanceUpdate) -> InstanceOut:
    service.windows.change(session, ctx, instance_id, data)
    return service.windows.read(session, ctx, instance_id)


@router.delete(
    "/instances/{instance_id}", operation_id="deleteInstance", status_code=status.HTTP_204_NO_CONTENT
)
def delete_instance(ctx: User, session: DB, instance_id: uuid.UUID) -> None:
    service.windows.delete(session, ctx, instance_id)


@router.post("/instances/{instance_id}/start", operation_id="startInstance")
def start_instance(ctx: User, session: DB, instance_id: uuid.UUID) -> InstanceOut:
    service.start(session, ctx, instance_id)
    return service.windows.read(session, ctx, instance_id)


@router.post("/instances/{instance_id}/stop", operation_id="stopInstance")
def stop_instance(ctx: User, session: DB, instance_id: uuid.UUID) -> InstanceOut:
    service.stop(session, ctx, instance_id)
    return service.windows.read(session, ctx, instance_id)


@router.post(
    "/instances/{instance_id}/focus", operation_id="focusInstance", status_code=status.HTTP_202_ACCEPTED
)
def focus_instance(ctx: User, session: DB, instance_id: uuid.UUID) -> None:
    service.focus(session, ctx, instance_id)


@router.post(
    "/instances/{instance_id}/duplicate",
    operation_id="duplicateInstance",
    status_code=status.HTTP_201_CREATED,
)
def duplicate_instance(ctx: User, session: DB, instance_id: uuid.UUID) -> InstanceOut:
    row = service.windows.duplicate(session, ctx, instance_id)
    return service.windows.read(session, ctx, row.id)


@router.post("/instances/{instance_id}/keep", operation_id="keepTemporaryInstance")
def keep_temporary_instance(ctx: User, session: DB, instance_id: uuid.UUID, data: KeepIn) -> InstanceOut:
    """Move a temporary window's folder to a place of its own. From then on it is a window like others."""
    service.temporary.keep(session, ctx, instance_id, data.path)
    return service.windows.read(session, ctx, instance_id)


@router.post("/instances/{instance_id}/verify", operation_id="verifyInstance")
def verify_instance(ctx: User, session: DB, instance_id: uuid.UUID) -> InstanceOut:
    service.verify(session, ctx, instance_id)
    return service.windows.read(session, ctx, instance_id)


@router.post("/instances/{instance_id}/switch", operation_id="switchInstance")
def switch_instance(ctx: User, session: DB, instance_id: uuid.UUID, data: SwitchIn) -> InstanceOut:
    service.switch(session, ctx, instance_id, data)
    return service.windows.read(session, ctx, instance_id)


@router.get("/conversations", operation_id="listConversations")
def list_conversations(
    ctx: Reader,
    session: DB,
    q: Annotated[str, Query(max_length=100)] = "",
    provider: Annotated[str | None, Query(max_length=40)] = None,
    device_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=service.history.MOST)] = service.history.SHOWN,
) -> list[ConversationOut]:
    """Newest first. ``q`` looks in titles, folders and names, never in what was said. As many as ``limit``:
    there may be more."""
    return service.history.listing(session, ctx, q=q, provider=provider, device_id=device_id, limit=limit)


@router.post("/conversations/{conversation_id}/resume", operation_id="resumeConversation")
def resume_conversation(
    ctx: User, session: DB, conversation_id: uuid.UUID, data: ResumeIn | None = None
) -> InstanceOut:
    """Go on with it. The answer is the window it opens in, or is open in already."""
    instance_id = service.history.resume(session, ctx, conversation_id, data or ResumeIn())
    return service.windows.read(session, ctx, instance_id)


@router.post(
    "/conversations/{conversation_id}/move",
    operation_id="moveConversation",
    status_code=status.HTTP_202_ACCEPTED,
)
def move_conversation(
    ctx: User, session: DB, conversation_id: uuid.UUID, data: MoveIn
) -> ConversationMoveOut:
    """Go on with it on another computer. The conversation goes there, sealed so that the server cannot read
    it; the code does not. It may take minutes: ``move`` of the conversation says how far it is and, once it
    is done, which window has opened there."""
    return service.moving.start(session, ctx, conversation_id, data)


# ------------------------------------------------------------------ the window seen from elsewhere


def _looking(request: Request) -> Looking:
    """One for the app: typing goes over the line somebody looks through."""
    if not hasattr(request.app.state, "looking"):
        request.app.state.looking = Looking(request.app.state.session_factory)
    return request.app.state.looking


Views = Annotated[Looking, Depends(_looking)]


@router.get("/instances/{instance_id}/last-words", operation_id="getLastWords")
def last_words(ctx: User, session: DB, instance_id: uuid.UUID) -> LastWords:
    """What the program wrote before it ended right at its start in our own terminal. Kept in the memory of
    its computer for ten minutes, or until the window is opened again."""
    return LastWords(text=service.windows.last_words(session, ctx, instance_id))


@router.get(
    "/instances/{instance_id}/screen",
    operation_id="watchInstanceScreen",
    response_class=StreamingResponse,
    responses={200: {"model": ScreenEvent, "description": "``ScreenEvent`` as server-sent events"}},
)
async def watch_instance_screen(
    ctx: User, instance_id: uuid.UUID, views: Views, request: Request
) -> StreamingResponse:
    """The terminal of a window: what is there to see, then what is new. It passes through, and is kept
    nowhere. A connection that breaks is opened again and starts with a clean terminal."""
    checked = signed_in.now()
    signed_in.remember(request, await views.computer_of(ctx, instance_id), checked)
    events = views.watch(ctx, instance_id)
    first = await anext(events)  # what goes wrong is an answer with a reason, not a stream that ends

    async def lines() -> AsyncIterator[str]:
        yield f"retry: 1000\ndata: {first.model_dump_json(exclude_none=True)}\n\n"
        with contextlib.suppress(AppError):
            async for event in events:
                yield f"data: {event.model_dump_json(exclude_none=True)}\n\n"

    return StreamingResponse(
        while_signed_in(request, lines()),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@router.post(
    "/instances/{instance_id}/screen/input",
    operation_id="typeIntoInstance",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def type_into_instance(ctx: User, instance_id: uuid.UUID, data: ScreenInput, views: Views) -> None:
    await views.type(ctx, instance_id, data)


@router.post(
    "/instances/{instance_id}/screen/size",
    operation_id="resizeInstanceScreen",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def resize_instance_screen(ctx: User, instance_id: uuid.UUID, data: ScreenSize, views: Views) -> None:
    await views.resize(ctx, instance_id, Size(cols=data.cols, rows=data.rows))

"""``/instances`` and ``/conversations``: windows of official tools, and what was talked about earlier."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status

from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES
from thingprism.modules.workspace.schemas import Feature
from thingprism.modules.workspace.service import WorkspaceContext, require_permission, requires_feature

from . import service
from .schemas import (
    ConversationOut,
    InstanceCreate,
    InstanceOut,
    InstanceUpdate,
    KeepIn,
    ResumeIn,
    StoppedAll,
    SwitchIn,
)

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
def list_conversations(ctx: Reader, session: DB) -> list[ConversationOut]:
    return service.history.listing(session, ctx)


@router.post("/conversations/{conversation_id}/resume", operation_id="resumeConversation")
def resume_conversation(
    ctx: User, session: DB, conversation_id: uuid.UUID, data: ResumeIn | None = None
) -> InstanceOut:
    """Go on with it. The answer is the window it opens in, or is open in already."""
    instance_id = service.history.resume(session, ctx, conversation_id, data or ResumeIn())
    return service.windows.read(session, ctx, instance_id)

"""``/devices``: the computers of a workspace."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status

from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES
from thingprism.modules.workspace.schemas import Feature
from thingprism.modules.workspace.service import WorkspaceContext, require_permission, requires_feature

from . import service, tools
from .schemas import DeviceOut, DeviceUpdate, ToolPath

router = APIRouter(
    prefix="/api/workspaces/{workspace_id}/devices",
    tags=["devices"],
    responses=ERROR_RESPONSES,
    dependencies=[Depends(requires_feature(Feature.ACCOUNTS))],
)
Reader = Annotated[WorkspaceContext, Depends(require_permission("devices.read"))]
User = Annotated[WorkspaceContext, Depends(require_permission("instances.use"))]


@router.get("", operation_id="listDevices")
def list_devices(ctx: Reader, session: DB) -> list[DeviceOut]:
    return service.listing(session, ctx)


@router.patch("/{device_id}", operation_id="updateDevice")
def update_device(ctx: User, session: DB, device_id: uuid.UUID, data: DeviceUpdate) -> DeviceOut:
    return service.change(session, ctx, device_id, data)


@router.delete("/{device_id}", operation_id="removeDevice", status_code=status.HTTP_204_NO_CONTENT)
def remove_device(ctx: User, session: DB, device_id: uuid.UUID) -> None:
    service.remove(session, ctx, device_id)


@router.post("/{device_id}/scan", operation_id="scanDevice", status_code=status.HTTP_202_ACCEPTED)
def scan_device(ctx: User, session: DB, device_id: uuid.UUID) -> None:
    """Look for tools, terminals and sign-ins again. The list shows them when the computer has answered."""
    service.scan(session, ctx, device_id)


@router.get("/{device_id}/tools/{provider}/candidates", operation_id="listToolCandidates")
def tool_candidates(
    ctx: User, session: DB, device_id: uuid.UUID, provider: str, mode: str = "cli"
) -> list[str]:
    return tools.candidates(session, ctx, device_id, provider, mode)


@router.put("/{device_id}/tools/{provider}", operation_id="setToolPath")
def set_tool_path(ctx: User, session: DB, device_id: uuid.UUID, provider: str, data: ToolPath) -> DeviceOut:
    return tools.choose(session, ctx, device_id, provider, data)

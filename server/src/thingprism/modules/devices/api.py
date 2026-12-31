"""``/devices``: the computers of a workspace."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, status

from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES
from thingprism.modules.workspace.schemas import Feature
from thingprism.modules.workspace.service import WorkspaceContext, require_permission, requires_feature

from . import custom, service, tools
from .schemas import (
    CustomToolIn,
    CustomToolOut,
    DeviceOut,
    DeviceUpdate,
    ToolActionOut,
    ToolApplyAccountIn,
    ToolApplyAccountOut,
    ToolApplyGatewayIn,
    ToolPath,
    ToolRevertAccountOut,
)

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
def remove_device(ctx: User, session: DB, device_id: uuid.UUID, sign_out: bool = False) -> None:
    """``sign_out``: it also deletes the sign-ins made here for it, as soon as it is online."""
    service.remove(session, ctx, device_id, sign_out=sign_out)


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


@router.post("/{device_id}/tools/{provider}/install", operation_id="installTool")
def install_tool(ctx: User, session: DB, device_id: uuid.UUID, provider: str) -> ToolActionOut:
    return tools.install(session, ctx, device_id, provider)


@router.post("/{device_id}/tools/{provider}/upgrade", operation_id="upgradeTool")
def upgrade_tool(ctx: User, session: DB, device_id: uuid.UUID, provider: str) -> ToolActionOut:
    return tools.upgrade(session, ctx, device_id, provider)


@router.post("/{device_id}/tools/{provider}/apply-account", operation_id="applyToolAccount")
def apply_tool_account(
    ctx: User, session: DB, device_id: uuid.UUID, provider: str, data: ToolApplyAccountIn
) -> ToolApplyAccountOut:
    return tools.apply_account(session, ctx, device_id, provider, data)


@router.post("/{device_id}/tools/{provider}/apply-gateway", operation_id="applyToolGateway")
def apply_tool_gateway(
    ctx: User, session: DB, request: Request, device_id: uuid.UUID, provider: str, data: ToolApplyGatewayIn
) -> ToolApplyAccountOut:
    return tools.apply_gateway(session, ctx, request.app.state.settings, device_id, provider, data)


@router.post("/{device_id}/tools/{provider}/revert-account", operation_id="revertToolAccount")
def revert_tool_account(ctx: User, session: DB, device_id: uuid.UUID, provider: str) -> ToolRevertAccountOut:
    return tools.revert_account(session, ctx, device_id, provider)


@router.get("/{device_id}/custom-tools", operation_id="listCustomTools")
def list_custom_tools(ctx: Reader, session: DB, device_id: uuid.UUID) -> list[CustomToolOut]:
    return custom.listing(session, ctx, device_id)


@router.post("/{device_id}/custom-tools", operation_id="addCustomTool", status_code=status.HTTP_201_CREATED)
def add_custom_tool(ctx: User, session: DB, device_id: uuid.UUID, data: CustomToolIn) -> CustomToolOut:
    """The computer looks for the program first. Only the person whose computer it is may do this."""
    return custom.save(session, ctx, device_id, data, None)


@router.put("/{device_id}/custom-tools/{tool_id}", operation_id="changeCustomTool")
def change_custom_tool(
    ctx: User, session: DB, device_id: uuid.UUID, tool_id: uuid.UUID, data: CustomToolIn
) -> CustomToolOut:
    return custom.save(session, ctx, device_id, data, tool_id)


@router.delete(
    "/{device_id}/custom-tools/{tool_id}",
    operation_id="removeCustomTool",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_custom_tool(ctx: User, session: DB, device_id: uuid.UUID, tool_id: uuid.UUID) -> None:
    custom.remove(session, ctx, device_id, tool_id)

"""Tools somebody added to a computer by a command, for AIs that are not built in.

It is a program that will run there, so only the person whose computer it is may add or change one. The
server's own computer belongs to whoever runs the server, not to the administrators of one of its
workspaces. The computer looks for the program before anything is saved.
"""

import uuid

from pydantic import ValidationError
from sqlalchemy.orm import Session

from thingprism.core.db import utcnow
from thingprism.core.errors import AppError, Conflict, Forbidden, NotFound
from thingprism.integrations.providers.common.custom_tool import (
    CommandUnclear,
    CustomTool,
    provider_id,
    words,
)
from thingprism.integrations.providers.registry import registry
from thingprism.modules.audit import service as audit
from thingprism.modules.identity.schemas import PlatformRole
from thingprism.modules.workspace.service import WorkspaceContext
from thingprism.runner.protocol import Kind

from . import service
from .known_tools import learn, rows_of, system_of
from .models import Device, DeviceCustomTool
from .reasons import reason
from .schemas import CustomToolIn, CustomToolOut

AT_MOST = 20


def _require_owner(session: Session, ctx: WorkspaceContext, device_id: uuid.UUID) -> Device:
    row = service.get(session, ctx.workspace_id, device_id)
    service.require_use(session, device_id, ctx.user.id, "manage")
    theirs = (
        row.owner_id == ctx.user.id
        if row.owner_id is not None
        else row.kind == "embedded" and (ctx.user.platform_role is PlatformRole.SUPERADMIN)
    )
    if not theirs:
        raise Forbidden.because(reason("custom_owner_only"))
    return row


def out(row: DeviceCustomTool) -> CustomToolOut:
    return CustomToolOut(
        id=row.id, provider=provider_id(row.id), device_id=row.device_id, name=row.name, command=row.command,
        home_variable=row.home_variable, path=row.path,
    )  # fmt: skip


def listing(session: Session, ctx: WorkspaceContext, device_id: uuid.UUID) -> list[CustomToolOut]:
    service.get(session, ctx.workspace_id, device_id)
    service.require_use(session, device_id, ctx.user.id, "view")
    return [out(row) for row in rows_of(session, device_id)]


def save(
    session: Session,
    ctx: WorkspaceContext,
    device_id: uuid.UUID,
    data: CustomToolIn,
    tool_id: uuid.UUID | None,
) -> CustomToolOut:
    """``tool_id``: the one to change; None: a new one. Its number stays, and with it its accounts."""
    device = _require_owner(session, ctx, device_id)
    row = _get(session, device_id, tool_id) if tool_id is not None else None
    if row is None and len(rows_of(session, device_id)) >= AT_MOST:
        raise Conflict.because(reason("custom_too_many", limit=AT_MOST))
    try:
        words(data.command, system_of(device))
        tool = CustomTool(
            id=row.id if row is not None else uuid.uuid4(),
            name=data.name.strip(), command=data.command.strip(), home_variable=data.home_variable,
        )  # fmt: skip
    except CommandUnclear as exc:
        raise AppError.because(reason(exc.code)) from None
    except ValidationError as exc:
        codes = [str(e["ctx"]["error"]) for e in exc.errors() if "ctx" in e and "error" in e["ctx"]]
        raise AppError.because(reason(codes[0] if codes else "custom_command_unclear")) from None
    if row is not None and row.home_variable != tool.home_variable:
        _nobody_uses(session, row)
    found = service.ask(session, device_id, Kind.CUSTOM_CHECK, {"tool": tool.model_dump(mode="json")})
    if row is None:
        row = DeviceCustomTool(
            id=tool.id, workspace_id=device.workspace_id, device_id=device_id, created_by=ctx.user.id
        )
        session.add(row)
    row.name, row.command, row.home_variable = tool.name, tool.command, tool.home_variable
    row.path, row.updated_at = str(found.get("path") or ""), utcnow()
    session.flush()
    learn(row, device)
    # The command itself is not written there: people do put keys into one.
    audit.record(
        session, ctx, "device.tool_saved", target_type="device", target_id=device_id,
        target_label=device.name, details={"tool": tool.name},
    )  # fmt: skip
    return out(row)


def _get(session: Session, device_id: uuid.UUID, tool_id: uuid.UUID) -> DeviceCustomTool:
    row = session.get(DeviceCustomTool, tool_id)
    if row is None or row.device_id != device_id:
        raise NotFound("这个工具不存在", code="custom_gone")
    return row


def _nobody_uses(session: Session, row: DeviceCustomTool) -> None:
    """Accounts keep their things where the variable points: with another one they would start empty."""
    if service.uses_provider(session, row.workspace_id, provider_id(row.id)):
        raise Conflict.because(reason("custom_in_use", name=row.name))


def remove(session: Session, ctx: WorkspaceContext, device_id: uuid.UUID, tool_id: uuid.UUID) -> None:
    device = _require_owner(session, ctx, device_id)
    row = _get(session, device_id, tool_id)
    _nobody_uses(session, row)
    audit.record(
        session, ctx, "device.tool_removed", target_type="device", target_id=device_id,
        target_label=device.name, details={"tool": row.name},
    )  # fmt: skip
    session.delete(row)
    session.flush()
    registry.forget_custom(provider_id(tool_id))

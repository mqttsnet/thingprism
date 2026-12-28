"""Pointing ThingPrism at a tool it did not find. The computer itself says what is there.

A program that is chosen runs at once, to be asked for its version, and from then on for everybody who opens
the tool there. So only the person whose computer it is chooses one (``service.require_own``)."""

import uuid
from typing import Any

from sqlalchemy.orm import Session

from thingprism.modules.workspace.service import WorkspaceContext
from thingprism.runner.protocol import Kind

from . import service
from .schemas import DeviceOut, ToolPath


def candidates(
    session: Session, ctx: WorkspaceContext, device_id: uuid.UUID, provider: str, mode: str
) -> list[str]:
    result = _ask(session, ctx, device_id, {"provider": provider, "mode": mode})
    return [str(path) for path in result.get("candidates") or []]


def choose(
    session: Session, ctx: WorkspaceContext, device_id: uuid.UUID, provider: str, data: ToolPath
) -> DeviceOut:
    if data.path is not None:
        _ask(session, ctx, device_id, {"provider": provider, "mode": data.mode, "path": data.path})
    row = service.require_own(session, ctx, device_id)
    session.refresh(row)
    key = f"{provider}:{data.mode}"
    paths = {name: path for name, path in row.tool_paths.items() if name != key}
    row.tool_paths = paths | ({key: data.path} if data.path is not None else {})
    session.flush()
    service.send(session, device_id, Kind.DETECT, {}, None)
    return service.read(session, ctx, device_id)


def _ask(
    session: Session, ctx: WorkspaceContext, device_id: uuid.UUID, payload: dict[str, Any]
) -> dict[str, Any]:
    service.require_own(session, ctx, device_id)
    return service.ask(session, device_id, Kind.CANDIDATES, payload, by=ctx.user.id)

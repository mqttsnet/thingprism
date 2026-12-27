"""Pointing ThingPrism at a tool it did not find. The computer itself says what is there."""

import time
import uuid
from typing import Any

from sqlalchemy.orm import Session

from thingprism.core.errors import AppError, BadGateway
from thingprism.core.schemas import Reason
from thingprism.modules.workspace.service import WorkspaceContext
from thingprism.runner.protocol import Kind

from . import service
from .models import DeviceCommand
from .reasons import reason
from .schemas import DeviceOut, ToolPath

WAIT_SECONDS = 25.0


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
    row = service.require_run(session, ctx, device_id)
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
    """Ask the computer and wait for it: a dialog is open and shows the answer at once."""
    row = service.require_run(session, ctx, device_id)
    service.require_online(session, device_id)
    command_id = service.send(session, device_id, Kind.CANDIDATES, payload, None)
    session.commit()  # the computer sees the command only now
    deadline = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < deadline:
        time.sleep(0.1)
        command = session.get(DeviceCommand, command_id, populate_existing=True)
        if command is None:
            break
        if command.finished_at is not None and command.answers:
            result = command.answers[-1]
            session.commit()
            if not result.get("ok"):
                raise AppError.because(Reason.model_validate(result["reason"]))
            return result
        session.commit()  # SQLite: do not hold on to an old view of the data
    raise BadGateway.because(reason("device_silent", name=row.name))

"""Asking a member's computer about its tools' files, and waiting for the answer.

Every request goes through ``devices.service``, which decides whether this member may do that on that
computer, and only its own person asks it anything here: an MCP server is a program that then runs as
them, and what is written into the files of their tools works in all their windows. The answers hold what
the files say now, so each of them brings the list up to date.
"""

import contextlib
import queue
import threading
import time
import uuid
from collections.abc import Iterator, Mapping
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from thingprism.core.db import only_waiting, utcnow
from thingprism.core.errors import AppError, BadGateway, Conflict, Forbidden
from thingprism.core.reasons import reason as any_reason
from thingprism.core.schemas import Reason
from thingprism.modules.devices import service as devices
from thingprism.modules.devices.service import Device
from thingprism.modules.workspace.service import WorkspaceContext

from . import merging
from .models import ToolkitDevice
from .reasons import reason

WAIT_SECONDS = 30.0
"""Starting an MCP server for the first time may download it."""

_waiting: dict[str, queue.SimpleQueue[dict[str, Any]]] = {}
_lock = threading.Lock()


def is_own(session: Session, ctx: WorkspaceContext, device_id: uuid.UUID) -> bool:
    """Whether it is this person's computer. That others may use it does not make it theirs."""
    return devices.belongs_to(devices.get(session, ctx.workspace_id, device_id), ctx.user)


def require_own(session: Session, ctx: WorkspaceContext, device_id: uuid.UUID) -> Device:
    row = devices.require_use(session, device_id, ctx.user.id, "run")
    if not is_own(session, ctx, device_id):
        raise Forbidden.because(reason("toolkit_owner_only", name=row.label))
    return row


def device_for(session: Session, ctx: WorkspaceContext, device_id: uuid.UUID | None) -> uuid.UUID:
    """The computer a page is about: the one it names, else one of the member's own, the server's first."""
    if device_id is not None:
        devices.get(session, ctx.workspace_id, device_id)
        return devices.require_use(session, device_id, ctx.user.id, "view").id
    usable = devices.usable_by(session, ctx)
    here = devices.local(session, ctx.workspace_id)
    if not usable:
        raise Conflict.because(reason("toolkit_no_device"))

    def order(id: uuid.UUID) -> tuple[bool, bool, bool, str]:
        server = here is not None and here.id == id
        return not is_own(session, ctx, id), not server, not devices.online(session, id), str(id)

    return min(usable, key=order)


def _is_here(session: Session, workspace_id: uuid.UUID, device_id: uuid.UUID) -> bool:
    here = devices.local(session, workspace_id)
    return here is not None and here.id == device_id


def ask(
    session: Session,
    ctx: WorkspaceContext,
    device_id: uuid.UUID,
    kind: str,
    payload: Mapping[str, Any],
    *,
    seconds: float = WAIT_SECONDS,
) -> dict[str, Any]:
    """Commits what was done so far, since the computer answers into the same database. Raises the
    computer's reason, or that it is silent."""
    name = require_own(session, ctx, device_id).label
    devices.require_online(session, device_id)
    ref = f"toolkit:{uuid.uuid4().hex}"
    # Secret values leave a computer only when it is this one.
    here = _is_here(session, ctx.workspace_id, device_id)
    asked = utcnow()
    with devices.places.one(device_id, name), _listening(ref) as answers:
        devices.send(session, device_id, kind, {**payload, "with_secrets": here}, ref, by=ctx.user.id)
        session.commit()
        try:
            with only_waiting(session):
                result = answers.get(timeout=seconds)
        except queue.Empty:
            raise BadGateway.because(any_reason("device_silent", name=name)) from None
    if result.get("ok") is False:
        why = result.get("reason")
        raise AppError.because(Reason.model_validate(why)) if why else BadGateway("电脑没有完成这个操作")
    if "state" in result or "mcp" in result:
        _wait_until_stored(session, device_id, asked)
    session.expire_all()
    return result


@contextlib.contextmanager
def _listening(ref: str) -> Iterator[queue.SimpleQueue[dict[str, Any]]]:
    answers: queue.SimpleQueue[dict[str, Any]] = queue.SimpleQueue()
    with _lock:
        _waiting[ref] = answers
    try:
        yield answers
    finally:
        with _lock:
            _waiting.pop(ref, None)


def _wait_until_stored(session: Session, device_id: uuid.UUID, asked: datetime) -> None:
    """The answer reaches us a moment before the transaction that stores it ends."""
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        row = session.get(ToolkitDevice, device_id, populate_existing=True)
        done = row is not None and row.synced_at is not None and row.synced_at >= asked
        session.commit()  # SQLite: do not hold on to an old view of the data
        if done:
            return
        time.sleep(0.02)


def ask_soon(session: Session, workspace_id: uuid.UUID, device_id: uuid.UUID) -> None:
    """A look at the files without waiting for it."""
    if devices.online(session, device_id):
        payload = {"with_secrets": _is_here(session, workspace_id, device_id)}
        devices.send(session, device_id, "toolkit_scan", payload, None)


@devices.on_result("toolkit_scan")
@devices.on_result("toolkit_apply")
def _answered(session: Session, device: Any, ref: str | None, result: dict[str, Any]) -> None:
    state = result.get("state") if isinstance(result.get("state"), dict) else result
    if isinstance(state, dict) and "mcp" in state and "skills" in state:
        merging.merge(session, device.workspace_id, device.id, state)
        session.flush()
    with _lock:
        waiting = _waiting.get(ref or "")
    if waiting is not None:
        waiting.put(result)

"""When somebody leaves a workspace: their own computers go with them.

What the workspace put on such a computer has to come off first, a seat of the team above all. So a
computer with something like that still to do stays connected for just this. It is shown to nobody, takes
no other command and tells nothing any more; with the last answer it is gone. One that never comes back is
forgotten after a while.
"""

import logging
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from thingprism.core import signed_in
from thingprism.core.db import utcnow
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.schemas import LeftToDo

from .models import Device, DeviceCommand
from .reasons import reason

log = logging.getLogger("thingprism.devices")
KEPT_FOR = timedelta(days=60)
"""As long as a command that has to happen waits."""
_going: list[Callable[[Session, Device], None]] = []


def on_let_go(handler: Callable[[Session, Device], None]) -> Callable[[Session, Device], None]:
    """``handler(session, device)`` right before a computer is disconnected, for what goes on there and
    would never be answered. What still has to come off it can be sent to it here (``MUST_HAPPEN``)."""
    _going.append(handler)
    return handler


def waiting(session: Session, device_id: uuid.UUID) -> list[DeviceCommand]:
    query = select(DeviceCommand).where(
        DeviceCommand.device_id == device_id, DeviceCommand.state.in_(("queued", "sent"))
    )
    return list(session.scalars(query))


def take(session: Session, row: Device) -> None:
    """The whole computer, before anything about it is changed: it may be asking for work at this moment,
    which takes the computer first and its commands second (``service.hold``). Whoever deletes it and has
    begun with the commands would wait for that request, and it for them."""
    session.refresh(row, with_for_update=True)


@workspace.on_member_going
def take_theirs(session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID) -> list[Device]:
    """All computers of this person, the whole of each (``take``): the computer first and what it was asked
    second, as everywhere (``service.hold``). Two that take them the other way round wait for each other."""
    theirs = select(Device).where(Device.workspace_id == workspace_id, Device.owner_id == user_id)
    return list(session.scalars(theirs.order_by(Device.id).with_for_update()))


@workspace.on_member_removed
def take_along(session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID) -> list[LeftToDo]:
    """This person's computers go: when they leave, and when they may have none here any more. Asked after
    the accounts module, which has said by then what must be signed out where. With the commit the token is
    worth nothing, and a computer that is waiting for work hears so at once."""
    left: list[LeftToDo] = []
    for row in take_theirs(session, workspace_id, user_id):
        name = row.label
        if let_go(session, row):
            left.append(LeftToDo(what=reason("device_leaving", name=name)))
    return left


def let_go(session: Session, row: Device) -> bool:
    """Disconnect it. True: something still has to come off it, and it stays connected for that alone."""
    from .service import MUST_HAPPEN, ring_after_commit

    take(session, row)
    for handler in _going:
        handler(session, row)
    ring_after_commit(session, row.id)  # it may be waiting for work: it hears so at once
    signed_in.ended(session, [row.id])
    due = False
    for command in waiting(session, row.id):
        if command.kind in MUST_HAPPEN:
            due = True
        else:
            command.state, command.finished_at, command.payload_sealed = "failed", utcnow(), ""
    if due:
        row.leaving_at, row.access = utcnow(), "owner"
        row.allow_view = row.allow_run = row.allow_manage = False
    else:
        session.delete(row)
    session.flush()
    return due


def finish(session: Session, row: Device | None) -> None:
    """After an answer: was it the last thing to do?"""
    if row is not None and row.leaving_at is not None and not waiting(session, row.id):
        log.info("computer %s has done its last and is disconnected", row.id)
        session.delete(row)


def forget_lost(session: Session, now: datetime) -> None:
    leaving = select(Device).where(Device.leaving_at.is_not(None)).order_by(Device.id)
    rows = session.scalars(leaving.with_for_update(skip_locked=True)).all()  # one at work comes next time
    for row in rows:
        if row.leaving_at is not None and (now - row.leaving_at > KEPT_FOR or not waiting(session, row.id)):
            session.delete(row)


@workspace.on_only_watching
def only_watching(session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID) -> list[LeftToDo] | None:
    """A viewer looks and starts nothing, so a computer of theirs has nothing to do for this workspace."""
    return take_along(session, workspace_id, user_id)

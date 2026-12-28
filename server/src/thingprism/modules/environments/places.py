"""Where the environments are: on which computers pages of an account were opened, and what was seen there."""

import uuid
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from thingprism.core.db import add_unless_there
from thingprism.modules.devices import service as devices
from thingprism.runner.environments import Seen

from .models import AccountEnvironment, EnvironmentPlace


def place(
    session: Session, workspace_id: uuid.UUID, device_id: uuid.UUID, identity_id: uuid.UUID | None
) -> EnvironmentPlace | None:
    """The environment on one computer, or ``None`` when nothing has happened there yet."""
    return session.scalar(
        select(EnvironmentPlace).where(
            EnvironmentPlace.workspace_id == workspace_id,
            EnvironmentPlace.device_id == device_id,
            EnvironmentPlace.identity_id.is_(None)
            if identity_id is None
            else EnvironmentPlace.identity_id == identity_id,
        )
    )


def noted(
    session: Session, workspace_id: uuid.UUID, device_id: uuid.UUID, identity_id: uuid.UUID | None
) -> EnvironmentPlace:
    """The same, written down when it is not yet."""
    row = place(session, workspace_id, device_id, identity_id)
    if row is None:
        new = EnvironmentPlace(workspace_id=workspace_id, identity_id=identity_id, device_id=device_id)
        row, _ = add_unless_there(session, new, lambda: place(session, workspace_id, device_id, identity_id))
    return row


def device_of(session: Session, workspace_id: uuid.UUID, identity_id: uuid.UUID) -> uuid.UUID | None:
    """The computer the account's pages were last opened on, or this server's own."""
    used = session.scalar(
        select(EnvironmentPlace.device_id)
        .where(
            EnvironmentPlace.workspace_id == workspace_id,
            EnvironmentPlace.identity_id == identity_id,
            EnvironmentPlace.opened_at.is_not(None),
        )
        .order_by(EnvironmentPlace.opened_at.desc())
    )
    local = devices.local(session, workspace_id)
    return used or (local.id if local else None)


def seen(
    session: Session, workspace_id: uuid.UUID, device_id: uuid.UUID | None, identity_id: uuid.UUID | None
) -> dict[str, Any]:
    """What the last check read on this computer, for the comparison before an import: exit, region,
    browser and hardware. ``None`` where it is not known. Without an identity: the computer itself."""
    row = place(session, workspace_id, device_id, identity_id) if device_id is not None else None
    found = Seen.model_validate(row.seen).model_dump(mode="json") if row is not None and row.seen else {}
    names = ("exit_ip", "timezone", "locale", "system", "browser", "webgl_renderer", "webgl_hash",
             "canvas_hash", "at")  # fmt: skip
    return {name: found.get(name) for name in names}


def clear(session: Session, identity_id: uuid.UUID) -> None:
    """Delete what the account's pages have stored, their sign-ins included, on every computer they were
    opened on. One that is off does it when it is next on."""
    rows = select(EnvironmentPlace).where(
        EnvironmentPlace.identity_id == identity_id, EnvironmentPlace.opened_at.is_not(None)
    )
    for row in session.scalars(rows).all():
        devices.send(session, row.device_id, "page_forget", {"identity_id": str(identity_id)}, None)
        row.opened_at = None


def forget(session: Session, identity_id: uuid.UUID) -> None:
    """The account is gone: its page data, what was chosen and what was noted go too."""
    clear(session, identity_id)
    session.flush()
    session.execute(delete(AccountEnvironment).where(AccountEnvironment.identity_id == identity_id))
    session.execute(delete(EnvironmentPlace).where(EnvironmentPlace.identity_id == identity_id))

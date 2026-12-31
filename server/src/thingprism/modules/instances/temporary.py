"""Temporary windows: how long their folders stay, and saving one from going.

A folder goes seven days after its window was last open, and never without having been announced a day
before. If the server was off meanwhile, the announcement comes first and the day is waited for. The
computer has the last word: it refuses while a window may still be open there.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from thingprism.core.errors import Conflict
from thingprism.core.trace import event
from thingprism.modules.accounts import service as accounts
from thingprism.modules.devices import service as devices
from thingprism.modules.devices.service import Device
from thingprism.modules.notifications import service as notifications
from thingprism.modules.notifications.schemas import CardAction, Category
from thingprism.modules.workspace.service import WorkspaceContext
from thingprism.runner.protocol import Kind

from . import windows
from .models import Instance
from .reasons import reason
from .showing import TOLD_BEFORE, until


def keep(session: Session, ctx: WorkspaceContext, instance_id: uuid.UUID, path: str) -> None:
    """Move the folder to where the user wants it, and wait: a dialog is open and shows what came of it."""
    row = windows.mine(session, ctx, instance_id)
    if not row.temporary:
        raise Conflict.because(reason("window_not_temporary"))
    if row.device_id is None or not row.working_dir:
        raise Conflict.because(reason("temporary_empty"))
    payload = {"instance_id": str(row.id), "path": path}
    devices.ask(session, row.device_id, Kind.KEEP_FOLDER, payload, str(row.id), by=ctx.user.id)
    session.refresh(row)
    windows.record(session, ctx, "instance.kept", row)


def _of(session: Session, ref: str | None) -> Instance | None:
    return session.get(Instance, uuid.UUID(ref)) if ref else None


@devices.on_result(Kind.KEEP_FOLDER)
def kept(session: Session, _device: Device, ref: str | None, result: dict[str, Any]) -> None:
    """Here and not in ``keep``: a large folder may take longer than anybody waits."""
    row = _of(session, ref)
    if row is not None and result.get("path"):
        row.temporary, row.temporary_told_at, row.working_dir = False, None, str(result["path"])


@devices.on_result(Kind.FORGET_FOLDER)
def forgotten(session: Session, _device: Device, ref: str | None, result: dict[str, Any]) -> None:
    """The folder is gone, and the window with it, unless it was opened again meanwhile."""
    row = _of(session, ref)
    if row is None or not result.get("ok") or not row.temporary or row.state not in windows.AT_REST:
        return
    event(
        "instance.temporary_gone", f"临时窗口「{row.name}」到期，已经删除", area="instance",
        workspace_id=row.workspace_id, refs={"device_id": row.device_id}, params={"name": row.name},
    )  # fmt: skip
    notifications.settle_about(session, row.workspace_id, row.id)
    session.delete(row)


def tidy(session: Session, now: datetime) -> None:
    rows = session.scalars(
        select(Instance).where(Instance.temporary.is_(True), Instance.state.in_(windows.AT_REST))
    ).all()
    goes = until(session, rows)
    for row in rows:
        if row.device_id is None:
            session.delete(row)  # its computer is not connected any more; what is there stays there
        elif row.temporary_told_at is None:
            if now >= goes[row.id] - TOLD_BEFORE:
                _tell(session, row, now)
        elif now >= goes[row.id] and devices.online(session, row.device_id):
            devices.send(
                session, row.device_id, Kind.FORGET_FOLDER, {"instance_id": str(row.id)}, str(row.id)
            )


def _tell(session: Session, row: Instance, now: datetime) -> None:
    row.temporary_told_at = now
    notifications.notify(
        session,
        row.workspace_id,
        [row.created_by],
        Category.TEMPORARY_WINDOW,
        title=reason("note_temporary_goes", name=row.name),
        detail=reason("note_temporary_keep"),
        link=f"/w/{row.workspace_id}/work?id={row.id}",
        ref_id=row.id,
        card=accounts.cards.of_window(
            session,
            row.workspace_id,
            name=row.name,
            provider=row.provider,
            account_id=row.active_account_id,
            reader=row.created_by,
            line=reason("line_temporary_goes"),
            actions=[CardAction(do="keep_files")],
        ),
    )

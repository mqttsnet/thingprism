"""A window as the interface sees it."""

import uuid
from collections.abc import Collection, Mapping
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from thingprism.core.schemas import Reason
from thingprism.modules.devices.service import Device, is_online

from .models import Instance, InstanceRun
from .reasons import fix_for, reason
from .schemas import InstanceOut, InstanceState

SETTLED = ("stopped", "failed")
KEPT_FOR = timedelta(days=7)
"""The folder of a temporary window stays for so long after the window was last open."""
TOLD_BEFORE = timedelta(days=1)


def until(session: Session, rows: Collection[Instance]) -> dict[uuid.UUID, datetime]:
    """When the folders of these windows go. Not listed: the ones that are open, and all others."""
    closed = {row.id: row for row in rows if row.temporary and row.state in SETTLED}
    if not closed:
        return {}
    ended = session.execute(
        select(InstanceRun.instance_id, func.max(InstanceRun.ended_at))
        .where(InstanceRun.instance_id.in_(closed))
        .group_by(InstanceRun.instance_id)
    )
    last = {instance_id: at for instance_id, at in ended if at is not None}
    found: dict[uuid.UUID, datetime] = {}
    for row in closed.values():
        goes = last.get(row.id, row.created_at) + KEPT_FOR
        if row.temporary_told_at is not None:
            goes = max(goes, row.temporary_told_at + TOLD_BEFORE)
        found[row.id] = goes
    return found


def out(
    row: Instance,
    devices: Mapping[uuid.UUID, Device],
    usable: Collection[uuid.UUID],
    now: datetime,
    until: datetime | None = None,
    *,
    theirs: bool = False,
) -> InstanceOut:
    """``theirs``: it runs with another member's own account. That there is a window is no secret, since it
    takes up the computer; with which account, where and on what they work is."""
    device = devices.get(row.device_id) if row.device_id is not None else None
    state: InstanceState = row.state  # type: ignore[assignment]
    why = Reason.model_validate(row.state_reason) if row.state_reason else None
    if state not in SETTLED and (device is None or not is_online(device, now)):
        # What it does now nobody knows. The stored state stays: it is right again when the computer is back.
        state, why = "unknown", reason("device_offline", name=device.label if device else "?")
    return InstanceOut(
        id=row.id,
        name="" if theirs else row.name,
        provider=row.provider,
        device_id=row.device_id,
        working_dir="" if theirs else row.working_dir,
        temporary=row.temporary,
        temporary_until=until,
        open_mode=row.open_mode,  # type: ignore[arg-type]
        space=row.space,  # type: ignore[arg-type]
        copy_from=row.copy_from,
        account_id=None if theirs else row.account_id,
        pool_id=None if theirs else row.pool_id,
        active_account_id=None if theirs else row.active_account_id,
        via=row.via,  # type: ignore[arg-type]
        model=None if theirs else row.model,
        small_model=None if theirs else row.small_model,
        proxy_id=None if theirs else row.proxy_id,
        args="" if theirs else row.args,
        terminal=row.terminal,
        share=row.share,
        state=state,
        screen=row.screen and not theirs and state in ("running", "waiting"),
        state_since=row.state_since,
        state_reason=None if theirs else why,
        fix=fix_for(why.code) if why is not None and not theirs else None,
        verified=row.verified,
        conversation_id=None if theirs else row.conversation_id,
        started_at=row.started_at,
        last_used_at=row.last_used_at,
        created_at=row.created_at,
        mine=not theirs and (row.device_id is None or row.device_id in usable),
        theirs=theirs,
        trace_id=None if theirs else row.trace_id,
    )

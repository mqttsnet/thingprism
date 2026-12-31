"""When a person should hear of a window that they are not looking at: it waits for them, it has finished
something that took a while, or its computer cannot be reached any more.

Told is who opened it, else whose computer it is; nobody hears of other people's windows. What a tool does
not say of itself is not told either: that it waits is known of Claude Code only (``supports``).
"""

import contextlib
import uuid
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from thingprism.core.db import utcnow
from thingprism.core.reasons import reason, register_reasons
from thingprism.core.schemas import Reason
from thingprism.modules.accounts import service as accounts
from thingprism.modules.devices import service as devices
from thingprism.modules.devices.service import Device
from thingprism.modules.notifications import service as notifications
from thingprism.modules.notifications.schemas import Card, CardAction, Category

from .models import Instance, InstanceRun

WORTH_TELLING = timedelta(minutes=1)
"""What takes less is looked at while it runs."""

register_reasons(
    {
        "todo_waiting": ("「{name}」等你批准", "“{name}” waits for your approval"),
        "note_window_finished": ("「{name}」做完了", "“{name}” has finished"),
        "note_computer_lost": ("「{name}」连不上了", "“{name}” cannot be reached any more"),
        "note_windows_there": ("上面还开着 {count} 个窗口", "{count} windows are still open there"),
    }
)
_busy_since: dict[uuid.UUID, datetime] = {}
"""Since when a window works. In memory: after a restart what was going on then is not told as finished."""


_in_front: Counter[tuple[uuid.UUID, uuid.UUID]] = Counter()
"""(person, window): how many pages of theirs show its screen right now."""


@contextlib.contextmanager
def in_front(user_id: uuid.UUID, instance_id: uuid.UUID) -> Iterator[None]:
    """While this person looks at the window's screen nothing pops up about it."""
    _in_front[user_id, instance_id] += 1
    try:
        yield
    finally:
        _in_front[user_id, instance_id] -= 1
        if not _in_front[user_id, instance_id]:
            del _in_front[user_id, instance_id]


@dataclass(frozen=True, slots=True)
class Before:
    state: str
    activity: str


def before(row: Instance) -> Before:
    return Before(row.state, row.activity)


def changed(session: Session, row: Instance, was: Before) -> None:
    """After a computer has told something about the window. Safe to call when nothing has changed."""
    if row.state == "waiting" and was.state != "waiting":
        _waits(session, row)
    elif row.state != "waiting" and was.state == "waiting":
        notifications.settle(session, row.workspace_id, f"waiting:{row.id}")
    if row.activity == "busy" and row.state == "running":
        _busy_since.setdefault(row.id, utcnow())
        return
    if row.state == "waiting":
        return  # still the same piece of work, which goes on after the answer
    since = _busy_since.pop(row.id, None)
    done = row.state == "running" and row.activity == "idle"
    if done and since is not None and utcnow() - since >= WORTH_TELLING:
        _finished(session, row, utcnow() - since)


def _person(session: Session, row: Instance) -> uuid.UUID | None:
    run = session.get(InstanceRun, row.run_id) if row.run_id is not None else None
    if run is not None and run.started_by is not None:
        return run.started_by
    if row.created_by is not None:
        return row.created_by
    device = session.get(Device, row.device_id) if row.device_id is not None else None
    return device.owner_id if device is not None else None


def _card(
    session: Session, row: Instance, person: uuid.UUID | None, line: Reason, *actions: CardAction
) -> Card:
    return accounts.cards.of_window(
        session,
        row.workspace_id,
        name=row.name,
        provider=row.provider,
        account_id=row.active_account_id,
        reader=person,
        line=line,
        actions=actions,
    )


def waiting_line(elsewhere: str | None) -> Reason:
    """``elsewhere``: the computer to go to, when it is not the server's own."""
    return reason("line_waiting") if elsewhere is None else reason("line_waiting_there", device=elsewhere)


def _waits(session: Session, row: Instance) -> None:
    person = _person(session, row)
    device = session.get(Device, row.device_id) if row.device_id is not None else None
    elsewhere = device.label if device is not None and device.kind != "embedded" else None
    notifications.notify(
        session,
        row.workspace_id,
        [person],
        Category.WAITING,
        title=reason("todo_waiting", name=row.name),
        link=f"/w/{row.workspace_id}/work?id={row.id}",
        ref_id=row.id,
        level="warning",
        matter=f"waiting:{row.id}",
        in_front=(person, row.id) in _in_front,
        card=_card(session, row, person, waiting_line(elsewhere), CardAction(do="approve")),
    )


def _finished(session: Session, row: Instance, took: timedelta) -> None:
    person = _person(session, row)
    notifications.notify(
        session,
        row.workspace_id,
        [person],
        Category.FINISHED,
        title=reason("note_window_finished", name=row.name),
        link=f"/w/{row.workspace_id}/work?id={row.id}",
        ref_id=row.id,
        level="success",
        in_front=(person, row.id) in _in_front,
        card=_card(session, row, person, _finished_line(took), CardAction(do="see_result")),
    )


def _finished_line(took: timedelta) -> Reason:
    hours, minutes = divmod(int(took.total_seconds()) // 60, 60)
    if hours:
        return reason("line_finished_hours", hours=hours, minutes=minutes)
    return reason("line_finished", minutes=max(1, minutes))


def lost_computers(session: Session, now: datetime) -> None:
    """The server's own computer is never lost: where it is not, there is nobody to tell."""
    rows = session.execute(
        select(Device, Instance)
        .join(Instance, Instance.device_id == Device.id)
        .where(
            Device.kind != "embedded",
            Device.leaving_at.is_(None),
            Instance.state.in_(("running", "waiting", "launching", "switching")),
        )
    )
    there: dict[uuid.UUID, tuple[Device, list[Instance]]] = {}
    for device, window in rows:
        there.setdefault(device.id, (device, []))[1].append(window)
    for device, open_ones in there.values():
        matter = f"computer:{device.id}"
        if devices.is_online(device, now):
            notifications.settle(session, device.workspace_id, matter)
            continue
        people = {_person(session, window) for window in open_ones}
        for person in people - {None}:
            theirs = [window for window in open_ones if _person(session, window) == person]
            notifications.notify(
                session,
                device.workspace_id,
                [person],
                Category.COMPUTER_LOST,
                title=reason("note_computer_lost", name=device.label),
                detail=reason("note_windows_there", count=len(theirs)),
                link=f"/w/{device.workspace_id}/settings/devices?id={device.id}",
                ref_id=device.id,
                level="warning",
                matter=matter,
                card=Card(
                    kind="computer",
                    name=device.label,
                    line=reason("line_computer_lost", count=len(theirs)),
                    actions=[CardAction(do="look")],
                ),
            )

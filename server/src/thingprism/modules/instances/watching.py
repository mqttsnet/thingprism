"""What open pages hear of windows: that the list has changed, and what each window is doing now.

A window is looked at from outside every two seconds, so this is all there is to tell: it opens, works,
waits for somebody, does nothing, changes its account, is cut off from its proxy, or is gone. What passes
between a tool and its vendor nobody here sees; its tokens come from the tool's own files (``counting``).
"""

import uuid
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass

from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from thingprism.core import live
from thingprism.core.db import utcnow
from thingprism.core.live_rows import follow, follow_with
from thingprism.core.schemas import Reason
from thingprism.modules.accounts.service import Account
from thingprism.modules.activity import service as activity
from thingprism.modules.activity.schemas import ActivitySource, SourceEvent, SourceState, Spent, SwitchedEvent
from thingprism.modules.devices import service as devices
from thingprism.modules.devices.service import Device
from thingprism.modules.proxies import service as proxies
from thingprism.modules.workspace.service import WorkspaceContext

from . import owning
from .models import ConversationMove, Instance
from .reasons import reason

CLOSED = ("stopped", "failed")
SEES = "usage.read"


def state_of(row: Instance) -> SourceState:
    match row.state:
        case "stopped" | "failed":
            return "gone"
        case "preparing" | "launching":
            return "opening"
        case "switching":
            return "switching"
        case "waiting":
            return "waiting"
    if row.state == "running" and row.activity in ("busy", "idle"):
        return "busy" if row.activity == "busy" else "idle"
    return "open"  # it is there; what it does cannot be seen


def _seen(
    row: Instance, cut: Mapping[uuid.UUID, Reason], proxy_id: uuid.UUID | None, minute: Sequence[Spent] = ()
) -> ActivitySource:
    state, why = state_of(row), Reason.model_validate(row.state_reason) if row.state_reason else None
    if state != "gone" and proxy_id is not None and proxy_id in cut:
        state, why = "cut", cut[proxy_id]
    return ActivitySource(
        id=row.id,
        kind="window",
        name=row.name,
        tool=row.provider,
        account_id=row.active_account_id or row.account_id,
        pool_id=row.pool_id,
        state=state,
        reason=why,
        minute=list(minute),
    )


@dataclass(frozen=True, slots=True)
class _Behind:
    """What is behind a window that its row does not say."""

    proxy_id: uuid.UUID | None
    """Its own proxy, else that of its account."""
    owner_id: uuid.UUID | None
    """Whose account it runs with, when that is somebody's own. Then only they hear of it."""


def _behind(session: Session, rows: Collection[Instance]) -> dict[uuid.UUID, _Behind]:
    used = {row.id: row.active_account_id or row.account_id for row in rows}
    wanted = {account_id for account_id in used.values() if account_id is not None}
    found: dict[uuid.UUID, uuid.UUID | None] = {}
    if wanted:
        query = select(Account.id, Account.proxy_id).where(Account.id.in_(wanted))
        found = {account_id: proxy_id for account_id, proxy_id in session.execute(query)}
    owners = owning.owners_of(session, rows)
    behind: dict[uuid.UUID, _Behind] = {}
    for row in rows:
        account_id = used[row.id]
        proxy_id = found.get(account_id) if account_id is not None else None
        behind[row.id] = _Behind(row.proxy_id or proxy_id, owners[row.id])
    return behind


def _tell(session: Session, rows: Iterable[Instance]) -> None:
    rows = list(rows)
    behind = _behind(session, rows)
    cut = proxies.blocked_many(session, {b.proxy_id for b in behind.values() if b.proxy_id is not None})
    for row in rows:
        live.tell(
            session,
            row.workspace_id,
            SourceEvent(source=_seen(row, cut, behind[row.id].proxy_id)),
            permission=SEES,
            user_id=behind[row.id].owner_id,
            device_id=row.device_id,
        )


def tell(session: Session, row: Instance) -> None:
    """For a change that was written with an ``update`` statement, which ``follow`` does not see."""
    live.changed(
        session, row.workspace_id, "instances", row.id, permission="instances.read", device_id=row.device_id
    )
    _tell(session, [row])


def switched(session: Session, row: Instance, before: uuid.UUID | None, why: Reason | None) -> None:
    if row.active_account_id is None or row.active_account_id == before:
        return
    told = SwitchedEvent(
        source_id=row.id,
        from_account_id=before,
        to_account_id=row.active_account_id,
        reason=why or reason("switch_by_hand"),
        at=utcnow(),
    )
    owner_id = owning.owner_of(session, row)
    live.tell(session, row.workspace_id, told, permission=SEES, user_id=owner_id, device_id=row.device_id)


def _changed(session: Session, row: Instance) -> None:
    """A window that is closed and was closed before is no source: a new one, or one with another name."""
    before = inspect(row).attrs.state.history.deleted
    if row.state in CLOSED and (not before or before[0] in CLOSED):
        return
    _tell(session, [row])


# When it was used last and the count of its changes interest nobody who looks at the list.
QUIET = {"last_used_at", "revision", "run_id", "trace_id", "remember", "temporary_told_at", "state_since"}
follow(
    Instance, "instances", permission="instances.read", device_id=lambda row: row.device_id,
    quiet={*QUIET, "activity"},
)  # fmt: skip
follow(
    ConversationMove, "conversations", permission="instances.read", id=lambda row: row.conversation_id,
    user_id=lambda row: row.started_by,
)  # fmt: skip
follow_with(Instance, _changed, quiet={*QUIET, "conversation_id", "verified"})
follow(
    Device,
    "devices",
    permission="devices.read",
    device_id=lambda row: row.id,
    quiet={"last_seen_at", "session_id"},
)


@activity.provide
def _sources(session: Session, ctx: WorkspaceContext) -> list[ActivitySource]:
    rows = session.scalars(
        select(Instance)
        .where(
            Instance.workspace_id == ctx.workspace_id,
            Instance.state.not_in(CLOSED),
            Instance.device_id.in_(devices.usable_by(session, ctx)),
        )
        .order_by(Instance.started_at)
    ).all()
    behind, minutes = _behind(session, rows), activity.minute_of_windows(session, ctx)
    rows = [row for row in rows if behind[row.id].owner_id in (None, ctx.user.id)]
    cut = proxies.blocked_many(session, {b.proxy_id for b in behind.values() if b.proxy_id is not None})
    return [_seen(row, cut, behind[row.id].proxy_id, minutes.get(row.id, ())) for row in rows]


@proxies.on_change
def _proxy_changed(session: Session, workspace_id: uuid.UUID, proxy_id: uuid.UUID) -> None:
    """A proxy went down or works again: the windows that go through it are cut off, or go on."""
    rows = session.scalars(
        select(Instance).where(Instance.workspace_id == workspace_id, Instance.state.not_in(CLOSED))
    ).all()
    behind = _behind(session, rows)
    _tell(session, [row for row in rows if behind[row.id].proxy_id == proxy_id])

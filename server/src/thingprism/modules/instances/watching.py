"""What open pages hear of windows: that the list has changed, and what each window is doing now.

A window is looked at from outside every two seconds, so this is all there is to tell: it opens, works,
waits for somebody, does nothing, changes its account, is cut off from its proxy, or is gone. What passes
between a tool and its vendor nobody here sees; its tokens come from the tool's own files (``counting``).
"""

import uuid
from collections.abc import Collection, Iterable, Mapping

from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from thingprism.core import live
from thingprism.core.db import utcnow
from thingprism.core.live_rows import follow, follow_with
from thingprism.core.schemas import Reason
from thingprism.modules.accounts.service import Account
from thingprism.modules.activity import service as activity
from thingprism.modules.activity.schemas import ActivitySource, SourceEvent, SourceState, SwitchedEvent
from thingprism.modules.devices import service as devices
from thingprism.modules.devices.service import Device
from thingprism.modules.proxies import service as proxies
from thingprism.modules.workspace.service import WorkspaceContext

from .models import Instance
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
    row: Instance, cut: Mapping[uuid.UUID, Reason], proxy_id: uuid.UUID | None, tokens: int = 0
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
        minute_tokens=tokens,
    )


def _proxies(session: Session, rows: Collection[Instance]) -> dict[uuid.UUID, uuid.UUID | None]:
    """Window -> the proxy it goes through: its own, else that of its account."""
    accounts = {row.active_account_id for row in rows if row.proxy_id is None and row.active_account_id}
    of_account: dict[uuid.UUID, uuid.UUID | None] = {}
    if accounts:
        found = session.execute(select(Account.id, Account.proxy_id).where(Account.id.in_(accounts)))
        of_account = {account_id: proxy_id for account_id, proxy_id in found}
    return {
        row.id: row.proxy_id or (of_account.get(row.active_account_id) if row.active_account_id else None)
        for row in rows
    }


def _tell(session: Session, rows: Iterable[Instance]) -> None:
    rows = list(rows)
    through = _proxies(session, rows)
    cut = proxies.blocked_many(session, {p for p in through.values() if p is not None})
    for row in rows:
        source = _seen(row, cut, through[row.id])
        live.tell(
            session, row.workspace_id, SourceEvent(source=source), permission=SEES, device_id=row.device_id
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
    live.tell(session, row.workspace_id, told, permission=SEES, device_id=row.device_id)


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
    through, tokens = _proxies(session, rows), activity.minute_tokens(session, ctx)
    cut = proxies.blocked_many(session, {p for p in through.values() if p is not None})
    return [_seen(row, cut, through[row.id], tokens.get(row.id, 0)) for row in rows]


@proxies.on_change
def _proxy_changed(session: Session, workspace_id: uuid.UUID, proxy_id: uuid.UUID) -> None:
    """A proxy went down or works again: the windows that go through it are cut off, or go on."""
    rows = session.scalars(
        select(Instance).where(Instance.workspace_id == workspace_id, Instance.state.not_in(CLOSED))
    ).all()
    through = _proxies(session, rows)
    _tell(session, [row for row in rows if through[row.id] == proxy_id])

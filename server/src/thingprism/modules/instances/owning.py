"""Whose window it is, and whose conversation.

A window that runs with somebody's own account, or takes one from their own pool, is theirs alone, also on a
computer that several people use. So is one with an API key or the gateway: whoever can type into it can read
the key it has. So is one that the owner of a computer has opened there, whatever its
account: sharing a computer lets others work on it, and does not let them watch its owner.

A conversation belongs to whoever has its account. Without one it was led before ThingPrism or outside of it,
with the tool's own sign-in: then it belongs to the owner of the computer. It stays theirs when they go on
with it here with an account of the team, and while they do, the window is theirs too.
"""

import uuid
from collections.abc import Collection
from datetime import timedelta

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from thingprism.integrations.providers.registry import registry
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.service import Account
from thingprism.modules.devices import service as devices
from thingprism.modules.devices.service import Device
from thingprism.modules.identity import service as identity
from thingprism.modules.pools.service import Pool
from thingprism.modules.workspace.service import WorkspaceContext

from .models import Conversation, Instance, InstanceRun

AT_REST = ("stopped", "failed")
LOGIN = "login"
ROUNDED = timedelta(seconds=2)
"""Some tools note the beginning in whole seconds."""


def owner_of(session: Session, row: Instance) -> uuid.UUID | None:
    """``None``: it belongs to nobody in particular, everybody who may use the computer may use it."""
    return owners_of(session, [row])[row.id]


def owners_of(session: Session, rows: Collection[Instance]) -> dict[uuid.UUID, uuid.UUID | None]:
    """For many windows at once, with as many questions as for one."""
    account_ids = {n for row in rows for n in (row.active_account_id, row.account_id) if n is not None}
    by_account = _owners(session, Account, account_ids)
    by_pool = _owners(session, Pool, {row.pool_id for row in rows})
    device_ids = {row.device_id for row in rows if row.device_id is not None}
    computers = {
        device.id: device for device in session.scalars(select(Device).where(Device.id.in_(device_ids)))
    }
    supers = (
        set(identity.superadmin_ids(session))
        if any(d.owner_id is None and d.kind == "embedded" for d in computers.values())
        else set[uuid.UUID]()
    )
    earlier = _with_an_earlier_conversation(session, rows)

    def owner(row: Instance) -> uuid.UUID | None:
        for account_id in (row.active_account_id, row.account_id):
            if (found := by_account.get(account_id)) is not None:
                return found
        if (found := by_pool.get(row.pool_id)) is not None:
            return found
        if row.created_by is not None and (row.via, row.active_via) != (LOGIN, LOGIN):
            return row.created_by
        device = computers.get(row.device_id) if row.device_id is not None else None
        if device is None:
            return None
        at_home = {device.owner_id} if device.owner_id is not None else supers
        if row.created_by is not None and row.created_by in at_home:
            return row.created_by
        started_by = earlier.get(row.id)
        return (device.owner_id or started_by) if row.id in earlier else None

    return {row.id: owner(row) for row in rows}


def name_for_all(session: Session, row: Instance) -> str:
    """What the log may call it. The log is read by the whole workspace, except what is about somebody's own
    account: that only they find there, so then its name can stand. Else a window of somebody's own is
    called by its tool."""
    if owner_of(session, row) is None:
        return row.name
    account_id = row.active_account_id or row.account_id
    account = session.get(Account, account_id) if account_id is not None else None
    if account is not None and account.owner_id is not None:
        return row.name
    provider = registry.get(row.provider)
    return provider.descriptor.name if provider is not None else row.provider


def _owners(
    session: Session, kind: type[Account] | type[Pool], ids: Collection[uuid.UUID | None]
) -> dict[uuid.UUID | None, uuid.UUID]:
    """Of these, the ones that belong to somebody."""
    wanted = [number for number in ids if number is not None]
    if not wanted:
        return {}
    query = select(kind.id, kind.owner_id).where(kind.id.in_(wanted))
    return {number: owner_id for number, owner_id in session.execute(query) if owner_id is not None}


def _with_an_earlier_conversation(
    session: Session, rows: Collection[Instance]
) -> dict[uuid.UUID, uuid.UUID | None]:
    """The open windows that go on with one that belongs to the owner of the computer -> who started it."""
    talking = [
        row.id for row in rows if row.conversation_id is not None and row.state not in AT_REST and row.run_id
    ]
    if not talking:
        return {}
    found = session.execute(
        select(Instance.id, InstanceRun, Conversation)
        .join(InstanceRun, InstanceRun.id == Instance.run_id)
        .join(
            Conversation,
            and_(
                Conversation.device_id == Instance.device_id,
                Conversation.provider == Instance.provider,
                Conversation.external_id == Instance.conversation_id,
            ),
        )
        .where(Instance.id.in_(talking), Conversation.account_id.is_(None))
    )
    return {number: run.started_by for number, run, talk in found if was_there_before(talk, run)}


# ------------------------------------------------------------------ conversations


def visible(session: Session, ctx: WorkspaceContext) -> ColumnElement[bool]:
    """The conversations this member may see, go on with and take along."""
    usable = devices.usable_by(session, ctx)
    used = select(Conversation.account_id).where(
        Conversation.workspace_id == ctx.workspace_id, Conversation.device_id.in_(usable)
    )
    known = session.scalars(select(Account).where(Account.id.in_(used))).all()
    allowed = {account.id for account in known if accounts.may_use(session, ctx, account) is None}
    return and_(
        Conversation.workspace_id == ctx.workspace_id,
        Conversation.device_id.in_(usable),
        or_(
            Conversation.account_id.in_(allowed),
            and_(
                Conversation.account_id.is_(None), Conversation.device_id.in_(devices.owned_by(session, ctx))
            ),
        ),
    )


def was_there_before(row: Conversation, run: InstanceRun) -> bool:
    """It began before this start, so it was not made there. Both times are of the computer's own clock.
    Whether we had it in our list before says nothing: that forgets, and does not have everything."""
    return row.began_at is None or row.began_at < run.started_at - ROUNDED

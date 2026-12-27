"""Whose window it is, and whose conversation.

A window that runs with somebody's own account, or takes one from their own pool, is theirs alone, also on a
computer that several people use. So is one that the owner of a computer has opened there, whatever its
account: sharing a computer lets others work on it, and does not let them watch its owner.

A conversation belongs to whoever has its account. Without one it was led before ThingPrism or outside of it,
with the tool's own sign-in: then it belongs to the owner of the computer. It stays theirs when they go on
with it here with an account of the team, and while they do, the window is theirs too.
"""

import uuid
from collections.abc import Callable
from datetime import timedelta

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.service import Account
from thingprism.modules.devices import service as devices
from thingprism.modules.devices.service import Device
from thingprism.modules.identity import service as identity
from thingprism.modules.pools.service import Pool
from thingprism.modules.workspace.service import WorkspaceContext

from .models import Conversation, Instance, InstanceRun

AT_REST = ("stopped", "failed")
ROUNDED = timedelta(seconds=2)
"""Some tools note the beginning in whole seconds."""


def owner_of(session: Session, row: Instance) -> uuid.UUID | None:
    """``None``: it belongs to nobody in particular, everybody who may use the computer may use it."""
    for account_id in (row.active_account_id, row.account_id):
        account = session.get(Account, account_id) if account_id is not None else None
        if account is not None and account.owner_id is not None:
            return account.owner_id
    pool = session.get(Pool, row.pool_id) if row.pool_id is not None else None
    if pool is not None and pool.owner_id is not None:
        return pool.owner_id
    if row.created_by is not None and row.device_id is not None:
        device = session.get(Device, row.device_id)
        if device is not None and devices.belongs_to_id(session, device, row.created_by):
            return row.created_by
    return _of_its_conversation(session, row)


def others(session: Session, ctx: WorkspaceContext) -> Callable[[Instance], bool]:
    """For a whole list: whether a window is another member's."""
    theirs = accounts.hidden_from(session, ctx)
    pools = set(
        session.scalars(
            select(Pool.id).where(
                Pool.workspace_id == ctx.workspace_id,
                Pool.owner_id.is_not(None),
                Pool.owner_id != ctx.user.id,
            )
        )
    )
    supers = set(identity.superadmin_ids(session))
    at_home = select(Instance.id, Instance.created_by).join(Device, Device.id == Instance.device_id)
    opened = session.execute(
        at_home.where(
            Instance.workspace_id == ctx.workspace_id,
            Instance.created_by.is_not(None),
            Instance.created_by != ctx.user.id,
            or_(
                Device.owner_id == Instance.created_by,
                and_(Device.kind == "embedded", Device.owner_id.is_(None), Instance.created_by.in_(supers)),
            ),
        )
    )
    talking = session.scalars(
        select(Instance)
        .join(Conversation, _is_led_in())
        .where(Instance.workspace_id == ctx.workspace_id, Conversation.account_id.is_(None))
    )
    private = {row.id for row in talking if _of_its_conversation(session, row) not in (None, ctx.user.id)}
    private |= {instance_id for instance_id, _ in opened}
    return lambda row: (
        row.active_account_id in theirs
        or row.account_id in theirs
        or row.pool_id in pools
        or row.id in private
    )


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


def _is_led_in() -> ColumnElement[bool]:
    return and_(
        Conversation.device_id == Instance.device_id,
        Conversation.provider == Instance.provider,
        Conversation.external_id == Instance.conversation_id,
    )


def _of_its_conversation(session: Session, row: Instance) -> uuid.UUID | None:
    if row.conversation_id is None or row.device_id is None or row.state in AT_REST or row.run_id is None:
        return None
    found = session.scalars(
        select(Conversation).where(
            Conversation.device_id == row.device_id,
            Conversation.provider == row.provider,
            Conversation.external_id == row.conversation_id,
        )
    ).first()
    run = session.get(InstanceRun, row.run_id)
    if found is None or run is None or found.account_id is not None or not was_there_before(found, run):
        return None
    device = session.get(Device, row.device_id)
    return (device.owner_id if device is not None else None) or run.started_by

"""Whose window it is, and whose conversation.

A window that runs with somebody's own account, or takes one from their own pool, is theirs alone, also on a
computer that several people use.

A conversation belongs to whoever has its account. Without one it was led before ThingPrism or outside of it,
with the tool's own sign-in: then it belongs to the owner of the computer. It stays theirs when they go on
with it here with an account of the team, and while they do, the window is theirs too.
"""

import uuid
from collections.abc import Callable

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from thingprism.core.ids import made_at
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.service import Account
from thingprism.modules.devices import service as devices
from thingprism.modules.devices.service import Device
from thingprism.modules.pools.service import Pool
from thingprism.modules.workspace.service import WorkspaceContext

from .models import Conversation, Instance, InstanceRun

AT_REST = ("stopped", "failed")


def owner_of(session: Session, row: Instance) -> uuid.UUID | None:
    """``None``: it belongs to nobody in particular, everybody who may use the computer may use it."""
    for account_id in (row.active_account_id, row.account_id):
        account = session.get(Account, account_id) if account_id is not None else None
        if account is not None and account.owner_id is not None:
            return account.owner_id
    pool = session.get(Pool, row.pool_id) if row.pool_id is not None else None
    if pool is not None and pool.owner_id is not None:
        return pool.owner_id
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
    talking = session.scalars(
        select(Instance)
        .join(Conversation, _is_led_in())
        .where(Instance.workspace_id == ctx.workspace_id, Conversation.account_id.is_(None))
    )
    private = {row.id for row in talking if _of_its_conversation(session, row) not in (None, ctx.user.id)}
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
    """It was led before this start, so the start did not make it, and does not change whose it is."""
    return row.account_id is None and made_at(row.id) < run.started_at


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
    if found is None or run is None or not was_there_before(found, run):
        return None
    device = session.get(Device, row.device_id)
    return (device.owner_id if device is not None else None) or run.started_by

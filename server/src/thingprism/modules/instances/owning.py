"""Whose window it is. One that runs with somebody's own account, or takes one from their own pool, is
theirs alone, also on a computer that several people use."""

import uuid
from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.service import Account
from thingprism.modules.pools.service import Pool
from thingprism.modules.workspace.service import WorkspaceContext

from .models import Instance


def owner_of(session: Session, row: Instance) -> uuid.UUID | None:
    """``None``: it belongs to nobody in particular, everybody who may use the computer may use it."""
    for account_id in (row.active_account_id, row.account_id):
        account = session.get(Account, account_id) if account_id is not None else None
        if account is not None and account.owner_id is not None:
            return account.owner_id
    pool = session.get(Pool, row.pool_id) if row.pool_id is not None else None
    return pool.owner_id if pool is not None else None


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
    return lambda row: row.active_account_id in theirs or row.account_id in theirs or (row.pool_id in pools)

"""Who may use a pool. Owners and admins may use all of them; everybody else only those granted to them,
up to their tokens of the month."""

import uuid
from collections.abc import Sequence

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from thingprism.core.db import utcnow
from thingprism.core.errors import AppError, Conflict, Forbidden
from thingprism.integrations.providers.registry import registry
from thingprism.modules.accounts import service as accounts
from thingprism.modules.audit import service as audit
from thingprism.modules.usage import service as usage
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.schemas import ROLE_RANK, Role
from thingprism.modules.workspace.service import WorkspaceContext

from .deciding import get, member_rows
from .models import Pool, PoolGrant
from .schemas import PoolGrantIn, PoolGrantOut


def admin(ctx: WorkspaceContext) -> bool:
    return ROLE_RANK[ctx.role] >= ROLE_RANK[Role.ADMIN]


def granted(session: Session, ctx: WorkspaceContext) -> set[uuid.UUID]:
    return set(
        session.scalars(
            select(PoolGrant.pool_id).where(
                PoolGrant.workspace_id == ctx.workspace_id, PoolGrant.user_id == ctx.user.id
            )
        )
    )


def shared(session: Session, pool_id: uuid.UUID) -> bool:
    return session.scalar(select(PoolGrant.user_id).where(PoolGrant.pool_id == pool_id).limit(1)) is not None


def personal(provider_id: str) -> bool:
    """The vendor allows its accounts to one person only."""
    found = registry.get(provider_id)
    return found is not None and found.descriptor.personal_only


def require_use(session: Session, ctx: WorkspaceContext, pool_id: uuid.UUID) -> Pool:
    """The pool, unless this member may not start anything with it."""
    pool = get(session, ctx.workspace_id, pool_id)
    if admin(ctx):
        return pool
    grant = session.get(PoolGrant, (pool.id, ctx.user.id))
    if grant is None:
        raise Forbidden("这个号池没有授权给你", code="pool_not_granted")
    if grant.monthly_tokens is not None:
        used = usage.tokens_this_month(session, ctx.workspace_id, utcnow()).get(ctx.user.id, 0)
        if used >= grant.monthly_tokens:
            raise Forbidden("你这个月的用量已经到上限", code="pool_limit_reached")
    return pool


def list_grants(session: Session, ctx: WorkspaceContext) -> list[PoolGrantOut]:
    rows = session.scalars(
        select(PoolGrant).where(PoolGrant.workspace_id == ctx.workspace_id).order_by(PoolGrant.created_at)
    )
    return [PoolGrantOut(pool_id=g.pool_id, user_id=g.user_id, monthly_tokens=g.monthly_tokens) for g in rows]


def set_grants(
    session: Session, ctx: WorkspaceContext, pool_id: uuid.UUID, data: Sequence[PoolGrantIn]
) -> list[PoolGrantOut]:
    """Replace who may use the pool."""
    pool = get(session, ctx.workspace_id, pool_id)
    wanted = {g.user_id: g for g in data}
    if wanted.keys() - workspace.member_ids(session, ctx.workspace_id).keys():
        raise AppError("只能授权给这个工作区的成员", code="pool_grant_stranger")
    ids = [r.account_id for r in member_rows(session, [pool.id])[pool.id]]
    if wanted and any(personal(a.provider) for a in accounts.rows_of(session, ctx.workspace_id, ids)):
        raise Conflict("里面有只允许本人使用的账号，不能授权给别人", code="pool_personal_account")
    session.execute(delete(PoolGrant).where(PoolGrant.pool_id == pool.id))
    for grant in wanted.values():
        session.add(
            PoolGrant(
                pool_id=pool.id,
                user_id=grant.user_id,
                workspace_id=ctx.workspace_id,
                monthly_tokens=grant.monthly_tokens,
            )
        )
    session.flush()
    audit.record(
        session,
        ctx,
        "pool.updated",
        target_type="pool",
        target_id=pool.id,
        target_label=pool.name,
        details={"fields": ["grants"], "members": len(wanted)},
    )
    return [g for g in list_grants(session, ctx) if g.pool_id == pool.id]
